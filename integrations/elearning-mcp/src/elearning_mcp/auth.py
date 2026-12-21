"""Private local SSO and explicit Secret Service storage; never an MCP tool."""

import base64
from contextlib import contextmanager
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

from .client import Client
from .credentials import SecretStore
from .policy import ElearningError, ORIGIN, ReadOp, SUPPORTED_BRANCHES, token_value


RUNTIME_PREFIX = "ea-"
SOCKET_SUFFIX = "/org.chromium.Chromium.XXXXXX/SingletonSocket"
LIVE_LOCATION = "() => ({origin: window.location.origin, pathname: window.location.pathname})"


def repository_root():
    for candidate in Path(__file__).resolve().parents:
        if (candidate / ".git").exists() and (candidate / "pyproject.toml").is_file():
            if len(candidate.parts) >= 4:
                return candidate
    raise ElearningError("Cannot identify the approved repository runtime root from this installation.")


def scratch_directory():
    root = repository_root() / ".tmp"
    if root.is_symlink():
        raise ElearningError("Repository scratch must not be a symlink.")
    root.mkdir(mode=0o700, exist_ok=True)
    details = root.stat()
    if not root.is_dir() or details.st_uid != os.getuid() or details.st_mode & 0o022:
        raise ElearningError("Repository scratch is not a safe user-owned directory.")
    return root


def check_runtime(runtime):
    if not runtime.is_absolute() or len(os.fsencode(str(runtime) + SOCKET_SUFFIX)) > 107:
        raise ElearningError("Repository runtime path is too long for Chromium's local socket. No browser was started.")


def browser_directory(scratch):
    value = os.getenv("PLAYWRIGHT_BROWSERS_PATH", "")
    if not value:
        raise ElearningError("Set PLAYWRIGHT_BROWSERS_PATH to the approved browser installation under repository .tmp.")
    path = Path(value).resolve(strict=True)
    if not path.is_dir() or not path.is_relative_to(scratch) or path == scratch:
        raise ElearningError("Browser installation must remain inside the approved repository scratch root.")
    return path


@contextmanager
def runtime_environment():
    scratch = scratch_directory()
    browser_directory(scratch)
    with tempfile.TemporaryDirectory(prefix=RUNTIME_PREFIX, dir=scratch) as name:
        runtime = Path(name)
        check_runtime(runtime)
        changes = {"TMPDIR": name, "TMP": name, "TEMP": name,
                   "XDG_CACHE_HOME": str(runtime / "cache"), "XDG_CONFIG_HOME": str(runtime / "config")}
        previous = {key: os.environ.get(key) for key in changes}
        os.environ.update(changes)
        try:
            yield runtime
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def decode_handoff(status, location, passport):
    if status not in (302, 303) or not isinstance(location, str) or len(location) > 4096:
        raise ElearningError("Unexpected mobile handoff. No token was saved.")
    match = re.fullmatch(r"moodlemobile://token=([A-Za-z0-9+/]+={0,2})", location)
    if not match:
        raise ElearningError("Unexpected mobile redirect. No destination was followed.")
    try:
        parts = base64.b64decode(match[1], validate=True).decode("ascii").split(":::")
    except (ValueError, UnicodeError):
        raise ElearningError("Malformed mobile handoff. No private response details printed.") from None
    marker = hashlib.md5((ORIGIN + passport).encode(), usedforsecurity=False).hexdigest()
    if len(parts) not in (2, 3) or not hmac.compare_digest(parts[0], marker):
        raise ElearningError("Mobile handoff does not match this portal and sign-in attempt.")
    return token_value(parts[1])


def obtain_token(api):
    passport = secrets.token_hex(24)
    response = api.get(ORIGIN + "/admin/tool/mobile/launch.php",
                       params={"service": "moodle_mobile_app", "passport": passport, "urlscheme": "moodlemobile"},
                       max_redirects=0, max_retries=0, timeout=30000, ignore_https_errors=False)
    try:
        return decode_handoff(response.status, response.headers.get("location", ""), passport)
    finally:
        response.dispose()


def verify_token(token):
    client = Client(lambda: token)
    try:
        with client.account() as account:
            courses = client.courses()
            return {"authentication": "verified", "course_count": len(courses),
                    "moodle_release": client.public(account.release),
                    "reviewed_content_branches": sorted(SUPPORTED_BRANCHES),
                    "advertised_reads": [operation.value for operation in ReadOp if operation.value in account.functions],
                    "file_downloads_advertised": account.download_files,
                    "content_access": "not tested", "server_token_may_remain_valid": True}
    finally:
        client.close()


def browser_sign_in(playwright, runtime, store, check_only=False):
    check_runtime(runtime)
    browser = playwright.chromium.launch(headless=False, chromium_sandbox=True, timeout=30000,
                                        env=dict(os.environ), downloads_path=str(runtime))
    try:
        context = browser.new_context(accept_downloads=False, ignore_https_errors=False, service_workers="block")
        try:
            page = context.new_page()
            if check_only:
                page.goto("about:blank", timeout=30000)
                return {"isolated_browser": "verified", "sandbox_requested": True, "university_access_tested": False}
            page.goto(ORIGIN + "/login/index.php", wait_until="domcontentloaded", timeout=30000)
            print("Use the blue university button; enter credentials only on login.auth.gr.", flush=True)
            input("After the normal signed-in Moodle page appears, press Enter here: ")
            current = page.evaluate(LIVE_LOCATION)
            if (not isinstance(current, dict) or current.get("origin") != ORIGIN
                    or not isinstance(current.get("pathname"), str) or not current["pathname"].startswith("/")
                    or current["pathname"].startswith(("/login", "/auth/"))):
                raise ElearningError("Browser is not on a normal Moodle page. No token was requested.")
            print("Next: create/reuse a mobile token, read site information and your enrolled-course list.", flush=True)
            print("The token may allow writes or be shared with your phone. This helper will not revoke it.", flush=True)
            if input("Authorize account access now? Type yes: ").strip().lower() != "yes":
                raise ElearningError("Token access was not authorized. No token was requested.")
            token = obtain_token(context.request)
            try:
                result = verify_token(token)
                print("Token verified. No course contents or files were retrieved.", flush=True)
                print("Save/replace only this application's API token in the existing protected GNOME keyring?", flush=True)
                if input("Type yes to authorize durable credential storage: ").strip().lower() == "yes":
                    store.save(token, confirmed=True)
                    result["token_saved"] = True
                else:
                    result["token_saved"] = False
                return result
            finally:
                token = None
        finally:
            context.close()
    finally:
        browser.close()


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args in (["--help"], ["-h"]):
        print("Usage: elearning-auth [--check-keyring | --check-browser]")
        print("Normal sign-in requires a private terminal and separate token/storage confirmations.")
        return 0
    if args not in ([], ["--check-keyring"], ["--check-browser"]):
        print("Unsupported arguments. Never put credentials in command arguments.", file=sys.stderr)
        return 2
    try:
        if any(os.getenv(key) for key in ("DEBUG", "PWDEBUG", "CHROME_LOG_FILE", "NODE_OPTIONS")):
            raise ElearningError("Disable debug/logging overrides before authentication.")
        store = SecretStore()
        if args == ["--check-keyring"]:
            print(json.dumps(store.status(), indent=2))
            return 0
        check_only = args == ["--check-browser"]
        if not check_only:
            if not sys.stdin.isatty():
                raise ElearningError("Run authentication in a private local interactive terminal, not through MCP.")
            store.status()
        with runtime_environment() as runtime:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                result = browser_sign_in(playwright, runtime, store, check_only)
        print(json.dumps(result, indent=2))
        return 0
    except ElearningError as error:
        print(str(error), file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("Cancelled. A server token may remain valid. No automatic revocation was attempted.", file=sys.stderr)
        return 130
    except Exception:
        print("Authentication stopped on a browser, network or keyring failure. No private details printed; do not retry blindly.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
