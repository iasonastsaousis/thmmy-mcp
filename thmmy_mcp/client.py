"""Interactive SMF sign-in and read-only access to SMF and TinyPortal."""

import os
import re
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from threading import Lock

import requests
from bs4 import BeautifulSoup

BASE = "https://www.thmmy.gr/smf/index.php?"
USER_AGENT = "thmmy-mcp/0.1 (personal study client)"
TIMEOUT = (6, 20)
MAX_FILE = 24 * 1024 * 1024
MAX_HTML = 3 * 1024 * 1024
ACCESS_ERROR = (
    "THMMY denied access. Run thmmy-mcp --login in your terminal to refresh "
    "the session cookie and check that your account can open the link."
)


class ThmmyError(RuntimeError):
    pass


def cookie_path() -> Path:
    location = os.getenv("THMMY_COOKIE_FILE")
    return Path(location).expanduser() if location else Path.home() / ".config/thmmy-mcp/cookie"


def validate_cookie(cookie: str) -> str:
    if not re.fullmatch(r"[\w.-]+=[!-~]+(?:; *[\w.-]+=[!-~]+)*", cookie, re.ASCII):
        raise ThmmyError("Expected one line of name=value cookie pairs.")
    return cookie


def save_cookie(cookie: str) -> None:
    value = validate_cookie(cookie.strip())
    path = cookie_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(value.encode("ascii"))
    os.replace(tmp.name, path)


def read_cookie() -> str:
    path = cookie_path()
    if not os.getenv("THMMY_COOKIE_FILE") and not path.exists():
        return ""
    try:
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise ThmmyError("Cookie file must be private. Set permissions to 600.")
        cookie = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        raise ThmmyError("Cannot read the local THMMY cookie file.") from None
    return validate_cookie(cookie)


def login(username: str, password: str) -> None:
    """Submit the forum's non-JavaScript form once, then verify the new session."""
    if not username.strip() or not password:
        raise ThmmyError("Enter both a THMMY username and password.")
    login_url = BASE + "action=login"
    downloads_url = BASE + "action=tpmod;dl"
    try:
        with requests.Session() as session:
            session.headers["User-Agent"] = USER_AGENT
            page = session.get(login_url, timeout=TIMEOUT, allow_redirects=False)
            form = BeautifulSoup(page.content, "html.parser").select_one(
                'form#frmLogin[action*="action=login2"]'
            )
            if page.status_code != 200 or not form or not form.select_one('input[name="passwrd"]'):
                raise ThmmyError("THMMY login form unavailable. Try signing in with --set-cookie.")

            # Keep the initial session cookies. Never send credentials to a URL
            # taken from HTML or forward a POST through a redirect.
            fields = {
                "user": username.strip(), "passwrd": password,
                "cookielength": "43200", "hash_passwrd": "",
            }
            response = session.post(
                BASE + "action=login2", data=fields, headers={"Referer": login_url},
                timeout=TIMEOUT, allow_redirects=False,
            )
            if response.status_code not in (200, 302, 303):
                raise ThmmyError(f"THMMY sign-in failed (HTTP {response.status_code}).")

            # SMF can return HTTP 200 on failure. Check the actual Downloads page.
            check = session.get(downloads_url, timeout=TIMEOUT, allow_redirects=False)
            soup = BeautifulSoup(check.content, "html.parser")
            if check.status_code != 200 or not soup.select_one('div.nav a[href*="action=tpmod"]'):
                raise ThmmyError("Could not verify access to THMMY Downloads. Previous session unchanged.")
            if soup.select_one('form[action*="action=login2"]') or not soup.select_one(
                'a[href*="action=logout"], form[action*="action=logout"]'
            ):
                raise ThmmyError(
                    "THMMY did not confirm sign-in. Check your username and password "
                    "or sign in through your browser and use --set-cookie."
                )
            request = session.prepare_request(requests.Request("GET", downloads_url))
            cookie = request.headers.get("Cookie")
            if not cookie:
                raise ThmmyError("THMMY returned no session cookie.")
    except requests.RequestException:
        raise ThmmyError("Could not reach THMMY during sign-in. Check your connection.") from None
    save_cookie(cookie)


class Client:
    """One local user per process. Never follow URLs supplied by a post or tool."""

    def __init__(self):
        self._cache = OrderedDict()
        self._cookie = ""
        self._lock = Lock()
        self._next_request = 0.0

    def _fetch(self, query: str, limit: int) -> bytes:
        with self._lock:
            cookie = read_cookie()
            if cookie != self._cookie:
                self._cache.clear()
                self._cookie = cookie
            if query in self._cache:
                expires, data = self._cache.pop(query)
                if expires > time.monotonic():
                    self._cache[query] = (expires, data)
                    return data

            time.sleep(max(0, self._next_request - time.monotonic()))
            self._next_request = time.monotonic() + 1
            headers = {"User-Agent": USER_AGENT}
            if cookie:
                headers["Cookie"] = cookie
            try:
                with requests.get(
                    BASE + query, headers=headers, allow_redirects=False,
                    timeout=TIMEOUT, stream=True,
                ) as response:
                    if response.status_code in (401, 403) or response.is_redirect:
                        raise ThmmyError(ACCESS_ERROR)
                    if response.status_code != 200:
                        raise ThmmyError(f"THMMY returned HTTP {response.status_code}. Try again later.")
                    buf = bytearray()
                    for chunk in response.iter_content(65536):
                        buf.extend(chunk)
                        if len(buf) > limit:
                            raise ThmmyError(f"Response exceeds {limit // 1024**2} MiB.")
                    data = bytes(buf)
            except requests.RequestException:
                raise ThmmyError("Could not reach THMMY. Check network access and try again.") from None

            self._cache[query] = (time.monotonic() + 300, data)
            while len(self._cache) > 48 or sum(len(v[1]) for v in self._cache.values()) > MAX_FILE * 2:
                self._cache.popitem(last=False)
            return data

    def page(self, query: str) -> BeautifulSoup:
        data = self._fetch(query, MAX_HTML)
        soup = BeautifulSoup(data.decode("utf-8", "replace"), "html.parser")
        if soup.select_one('tr.titlebg + tr.windowbg td[style*="3ex"]') or (
            soup.title and soup.title.get_text(strip=True).lower() in {"login", "σύνδεση"}
        ):
            raise ThmmyError(ACCESS_ERROR)
        return soup

    def material(self, file_id: int, topic_id: int = 0) -> bytes:
        query = (f"action=dlattach;topic={topic_id}.0;attach={file_id}"
                 if topic_id else f"action=tpmod;dl=get{file_id}")
        data = self._fetch(query, MAX_FILE)
        if data.lstrip().startswith(b"<"):
            raise ThmmyError(ACCESS_ERROR)
        return data
