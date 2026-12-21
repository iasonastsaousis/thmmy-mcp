"""Interactive, memory-only proof of authorized AUTh Moodle API access."""

import base64
import binascii
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile


ORIGIN = "https://elearning.auth.gr"
LAUNCH_URL = ORIGIN + "/admin/tool/mobile/launch.php"
REST_URL = ORIGIN + "/webservice/rest/server.php"
SITE_INFO = "core_webservice_get_site_info"
COURSES = "core_enrol_get_users_courses"
MAX_RESPONSE = 2 * 1024 * 1024
TIMEOUT_MS = 30_000
RUNTIME_PREFIX = "ea-"
# Reserve the pinned Chromium build's socket suffix and Linux's terminating NUL.
CHROMIUM_SOCKET_SUFFIX = "/org.chromium.Chromium.XXXXXX/SingletonSocket"
MAX_SOCKET_PATH_BYTES = 107
LIVE_LOCATION_SCRIPT = "() => ({origin: window.location.origin, pathname: window.location.pathname})"
ADVERTISED = {
    "course_contents": ("core_course_get_contents",),
    "forum_listing": ("mod_forum_get_forums_by_courses",),
    "forum_discussions": (
        "mod_forum_get_forum_discussions", "mod_forum_get_forum_discussions_paginated",
    ),
    "forum_posts": ("mod_forum_get_discussion_posts",),
    "assignment_instructions": ("mod_assign_get_assignments",),
    "page_contents": ("mod_page_get_pages_by_courses",),
}


class ProbeError(RuntimeError):
    """Only fixed, non-sensitive messages may cross the command-line boundary."""


def decode_handoff(status: int, location: str, passport: str) -> str:
    if status not in (302, 303) or not isinstance(location, str) or len(location) > 4096:
        raise ProbeError("Unexpected mobile handoff. No token was saved; stop and review.")
    match = re.fullmatch(r"moodlemobile://token=([A-Za-z0-9+/]+={0,2})", location)
    if not match:
        raise ProbeError("Unexpected mobile redirect. No destination was followed.")
    try:
        parts = base64.b64decode(match[1], validate=True).decode("ascii").split(":::")
    except (ValueError, UnicodeError, binascii.Error):
        raise ProbeError("Malformed mobile handoff. No response details were printed.") from None
    # This marker is Moodle's protocol correlation check, not a password hash.
    marker = hashlib.md5((ORIGIN + passport).encode(), usedforsecurity=False).hexdigest()
    if len(parts) not in (2, 3) or not hmac.compare_digest(parts[0], marker):
        raise ProbeError("Mobile handoff does not match this portal and sign-in attempt.")
    if not re.fullmatch(r"[a-f0-9]{32}", parts[1]):
        raise ProbeError("Unexpected mobile token format. Stop and review.")
    # An optional private token is unnecessary for this proof and is not retained.
    return parts[1]


def obtain_token(api) -> str:
    passport = secrets.token_hex(24)
    response = api.get(
        LAUNCH_URL,
        params={"service": "moodle_mobile_app", "passport": passport, "urlscheme": "moodlemobile"},
        max_redirects=0, max_retries=0, timeout=TIMEOUT_MS, ignore_https_errors=False,
    )
    try:
        return decode_handoff(response.status, response.headers.get("location", ""), passport)
    finally:
        response.dispose()


def positive_id(value) -> bool:
    return type(value) is int and value > 0


def read_api(api, token: str, function: str, user_id: int | None = None):
    if function == SITE_INFO and user_id is None:
        fields = {}
    elif function == COURSES and positive_id(user_id):
        fields = {"userid": str(user_id)}
    else:
        raise ProbeError("API call is outside the probe's read-operation allowlist.")
    response = api.post(
        REST_URL,
        form={"wstoken": token, "wsfunction": function, "moodlewsrestformat": "json", **fields},
        max_redirects=0, max_retries=0, timeout=TIMEOUT_MS, ignore_https_errors=False,
    )
    try:
        if response.status != 200:
            raise ProbeError("API request was denied or redirected. No destination was followed.")
        body = response.body()
        if len(body) > MAX_RESPONSE:
            raise ProbeError("API response exceeded the probe's size limit.")
        try:
            result = json.loads(body)
        except (ValueError, UnicodeError):
            raise ProbeError("API returned an unexpected response. No response details were printed.") from None
        if isinstance(result, dict) and ("exception" in result or "errorcode" in result):
            raise ProbeError("Moodle rejected an API operation. Stop and review permissions.")
        return result
    finally:
        response.dispose()


def probe_access(api, token: str) -> dict:
    info = read_api(api, token, SITE_INFO)
    if (
        not isinstance(info, dict)
        or info.get("siteurl") not in (ORIGIN, ORIGIN + "/")
        or not positive_id(info.get("userid"))
        or not isinstance(info.get("username"), str)
        or not info["username"]
        or info["username"] == "guest"
    ):
        raise ProbeError("Site information did not confirm the expected portal and a signed-in user.")
    functions = info.get("functions")
    if not isinstance(functions, list) or not all(
        isinstance(item, dict) and isinstance(item.get("name"), str) for item in functions
    ):
        raise ProbeError("Moodle did not return a valid advertised-function list.")
    names = {item["name"] for item in functions}
    if COURSES not in names:
        raise ProbeError("The authenticated service does not advertise the course-list operation.")
    downloadfiles = info.get("downloadfiles")
    if type(downloadfiles) is not int or downloadfiles not in (0, 1):
        raise ProbeError("Moodle did not return a valid file-download permission indicator.")
    courses = read_api(api, token, COURSES, info["userid"])
    if not isinstance(courses, list) or not all(
        isinstance(item, dict) and positive_id(item.get("id")) for item in courses
    ):
        raise ProbeError("Moodle did not return a valid course list.")
    return {
        "authentication": "verified",
        "course_list": "verified",
        "course_count": len(courses),
        "advertised_only": {
            "file_downloads": bool(downloadfiles),
            **{label: any(name in names for name in candidates) for label, candidates in ADVERTISED.items()},
        },
        "content_access": "not tested",
        "token_saved": False,
        "server_token_may_remain_valid": True,
    }


def scratch_directory() -> Path:
    root = Path(__file__).resolve().parents[1]
    if len(root.parts) < 4 or not (root / "pyproject.toml").is_file():
        raise ProbeError("Cannot validate the project directory.")
    scratch = root / ".tmp"
    if scratch.is_symlink():
        raise ProbeError("The project temporary directory must not be a symlink.")
    scratch.mkdir(mode=0o700, exist_ok=True)
    details = scratch.stat()
    if not scratch.is_dir() or details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) & 0o022:
        raise ProbeError("The project temporary directory must be owned by this user and not writable by others.")
    return scratch


def check_browser_directory(scratch: Path) -> None:
    value = os.getenv("PLAYWRIGHT_BROWSERS_PATH", "")
    if not value:
        raise ProbeError("Set PLAYWRIGHT_BROWSERS_PATH to the approved project-local browser installation.")
    path = Path(value).resolve(strict=True)
    if not path.is_dir() or not path.is_relative_to(scratch) or path == scratch:
        raise ProbeError("Browser installation must be inside the project's temporary directory.")


def check_runtime_path(runtime: Path) -> None:
    if not runtime.is_absolute() or len(os.fsencode(str(runtime) + CHROMIUM_SOCKET_SUFFIX)) > MAX_SOCKET_PATH_BYTES:
        raise ProbeError("Runtime directory is too long for Chromium's local socket. Stop and review the project path.")


def browser_session(playwright, runtime: Path, check_only: bool) -> dict:
    check_runtime_path(runtime)
    browser = playwright.chromium.launch(
        headless=False, chromium_sandbox=True, timeout=TIMEOUT_MS,
        env=dict(os.environ), downloads_path=str(runtime),
    )
    try:
        context = browser.new_context(
            accept_downloads=False, ignore_https_errors=False, service_workers="block",
        )
        try:
            page = context.new_page()
            if check_only:
                page.goto("about:blank", timeout=TIMEOUT_MS)
                return {"isolated_browser": "verified", "sandbox_requested": True, "network_tested": False}
            page.goto(ORIGIN + "/login/index.php", timeout=TIMEOUT_MS, wait_until="domcontentloaded")
            print("Sign in using the blue university button in the separate browser.", flush=True)
            print("Enter credentials only on login.auth.gr; do not paste them into this terminal or chat.", flush=True)
            input("After the normal Moodle page appears, press Enter here: ")
            # Terminal input pauses sync event processing; page.url may still be cached.
            current = page.evaluate(LIVE_LOCATION_SCRIPT)
            if (
                not isinstance(current, dict) or current.get("origin") != ORIGIN
                or not isinstance(current.get("pathname"), str)
                or not current["pathname"].startswith("/")
                or current["pathname"].startswith(("/login", "/auth/"))
            ):
                raise ProbeError("The browser is not on a signed-in Moodle page. No token was requested.")
            print("Next: request a Moodle mobile token, then read site information and your course list.", flush=True)
            print("Moodle may create or reuse a long-lived token, including one used by your phone.", flush=True)
            print("It may allow writes; this helper does not use them. It will not save or revoke the token.", flush=True)
            if input("Authorize this account access now? Type yes to continue: ").strip().lower() != "yes":
                raise ProbeError("Account access was not authorized. No token was requested.")
            token = obtain_token(context.request)
            try:
                return probe_access(context.request, token)
            finally:
                token = None
        finally:
            context.close()
    finally:
        browser.close()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["--help"], ["-h"]):
        print("Usage: python tools/elearning_auth_probe.py [--check-browser]")
        print("Requires the isolated environment described in docs/elearning-auth-probe.md.")
        return 0
    if args not in ([], ["--check-browser"]):
        print("Unsupported arguments. Use --help; never put credentials in command arguments.", file=sys.stderr)
        return 2
    check_only = args == ["--check-browser"]
    try:
        if any(os.getenv(key) for key in ("DEBUG", "PWDEBUG", "CHROME_LOG_FILE", "NODE_OPTIONS")):
            raise ProbeError("Disable debug/logging overrides before running this authentication proof.")
        if not check_only and not sys.stdin.isatty():
            raise ProbeError("Run the account test in a private interactive local terminal.")
        scratch = scratch_directory()
        check_browser_directory(scratch)
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix=RUNTIME_PREFIX, dir=scratch) as name:
            runtime = Path(name)
            # Keep driver and browser scratch writes inside this run, not shared temp paths.
            changes = {
                "TMPDIR": name, "TMP": name, "TEMP": name,
                "XDG_CACHE_HOME": str(runtime / "cache"),
                "XDG_CONFIG_HOME": str(runtime / "config"),
            }
            previous = {key: os.environ.get(key) for key in changes}
            os.environ.update(changes)
            try:
                with sync_playwright() as playwright:
                    result = browser_session(playwright, runtime, check_only)
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
        print(json.dumps(result, indent=2))
        return 0
    except ProbeError as error:
        print(str(error), file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("Probe cancelled. No token was saved; a server-side token may still exist.", file=sys.stderr)
        return 130
    except Exception:
        # Library exceptions can contain redirect URLs or bodies, so never print them.
        print("Probe stopped: browser, dependency, network or protocol failure. No private details printed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
