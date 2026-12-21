"""Fixed-origin, bounded reads with no credential or browser-action endpoint."""

from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
from threading import RLock
import time

import requests

from .policy import (ElearningError, MAX_FILE, MAX_JSON, ORIGIN, REST_URL, ReadOp, TTL,
                     branch_for, file_url, form_for, identifier, token_value)


@dataclass(frozen=True)
class Account:
    user_id: int
    release: str
    functions: frozenset[str]
    download_files: bool
    generation: int


class Client:
    def __init__(self, token_loader, *, session=None, interval=1.0, clock=time.monotonic, sleep=time.sleep):
        self._loader = token_loader
        self._session = session or requests.Session()
        self._session.trust_env = False
        self._session.headers["User-Agent"] = "auth-elearning-mcp/0.1 (read and fetch only)"
        self._interval, self._clock, self._sleep = interval, clock, sleep
        self._lock = RLock()
        self._token = ""
        self._fingerprint = ""
        self._account = None
        self._cache = OrderedDict()
        self._next_request = 0.0
        self._scope = 0
        self.generation = 0

    def close(self):
        self._session.close()
        self._token = ""
        self._account = None
        self._cache.clear()

    def _adopt_token(self):
        token = token_value(self._loader())
        fingerprint = hashlib.sha256(token.encode()).hexdigest()
        if fingerprint != self._fingerprint:
            self._fingerprint, self._token = fingerprint, token
            self._account = None
            self._cache.clear()
            self.generation += 1

    def _response(self, url, fields, limit):
        self._sleep(max(0.0, self._next_request - self._clock()))
        self._next_request = self._clock() + self._interval
        try:
            self._session.cookies.clear()
            with self._session.post(url, data=fields, allow_redirects=False, stream=True,
                                    timeout=(6, 20), verify=True) as response:
                if response.status_code in (401, 403):
                    raise ElearningError("Portal access denied. Check permissions or sign in again privately.")
                if response.status_code == 429:
                    raise ElearningError("Portal rate limit reached. Stop and wait before another request.")
                if response.status_code != 200 or response.is_redirect:
                    raise ElearningError("Unexpected HTTP status or redirect. No destination was followed.")
                data = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ElearningError("Response exceeded the configured size limit.")
                return bytes(data), response.headers.get("Content-Type", "").lower()
        except requests.RequestException:
            raise ElearningError("Portal connection failed. No request details were printed and no retry was attempted.") from None
        finally:
            self._session.cookies.clear()

    def _json(self, operation, parameters):
        fields = form_for(operation, parameters)
        if not self._scope or not self._token:
            raise ElearningError("An authenticated read scope is required.")
        if operation is not ReadOp.SITE:
            if self._account is None or operation.value not in self._account.functions:
                raise ElearningError("This read function is not advertised by the authenticated service.")
        key = json.dumps(fields, sort_keys=True)
        if key in self._cache:
            expires, value, size = self._cache.pop(key)
            if expires > self._clock():
                self._cache[key] = (expires, value, size)
                return value
        raw, _ = self._response(REST_URL, {**fields, "wstoken": self._token}, MAX_JSON)
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ElearningError("Moodle returned an unexpected response. No raw content was printed.") from None
        if isinstance(value, dict) and ("exception" in value or "errorcode" in value):
            raise ElearningError("Moodle rejected the read operation. No action fallback was attempted.")
        self._cache[key] = (self._clock() + TTL, value, len(raw))
        while len(self._cache) > 32 or sum(item[2] for item in self._cache.values()) > 32 * 1024**2:
            self._cache.popitem(last=False)
        return value

    @contextmanager
    def account(self, *, content=False):
        with self._lock:
            if not self._scope:
                self._adopt_token()
            self._scope += 1
            try:
                info = self._json(ReadOp.SITE, {})
                if (not isinstance(info, dict) or info.get("siteurl") not in (ORIGIN, ORIGIN + "/")
                        or not isinstance(info.get("username"), str) or info["username"] in ("", "guest")):
                    raise ElearningError("Site information did not confirm the expected portal and signed-in user.")
                user_id = identifier(info.get("userid"))
                functions = info.get("functions")
                if not isinstance(functions, list) or not all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in functions):
                    raise ElearningError("Moodle did not return valid service capabilities.")
                release = info.get("release")
                if (not isinstance(release, str) or len(release) > 200
                        or type(info.get("downloadfiles")) is not int or info["downloadfiles"] not in (0, 1)):
                    raise ElearningError("Moodle did not return valid release/file capability information.")
                self._account = Account(user_id, release, frozenset(x["name"] for x in functions),
                                        info["downloadfiles"] == 1, self.generation)
                if content:
                    branch_for(release)
                yield self._account
            finally:
                self._scope -= 1

    def courses(self):
        if self._account is None:
            raise ElearningError("An authenticated account scope is required.")
        data = self._json(ReadOp.COURSES, {"userid": self._account.user_id})
        if not isinstance(data, list) or not all(isinstance(x, dict) and type(x.get("id")) is int and x["id"] > 0 for x in data):
            raise ElearningError("Moodle returned an invalid enrolled-course list.")
        return data

    def require_course(self, course_id):
        identifier(course_id)
        if not any(course["id"] == course_id for course in self.courses()):
            raise ElearningError("The selected course is not in this account's enrolled-course set.")

    def read(self, operation, **parameters):
        return self._json(operation, parameters)

    def file(self, url, limit=MAX_FILE):
        if not self._scope or self._account is None or not self._account.download_files:
            raise ElearningError("The authenticated service does not allow file retrieval.")
        branch_for(self._account.release)
        canonical = file_url(url)
        data, content_type = self._response(canonical, {"token": self._token}, min(limit, MAX_FILE))
        if "text/html" in content_type or data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
            raise ElearningError("File request returned HTML. No browser view or URL-token fallback was attempted.")
        if "json" in content_type:
            raise ElearningError("File request returned an API message, not a file.")
        return data

    def public(self, value):
        if isinstance(value, str):
            value = value.replace(self._token, "[credential redacted]") if self._token else value
            return re.sub(r"(?i)([?&](?:token|wstoken|privatetoken|key)=)[^\s&\"'<>]+", r"\1[redacted]", value)
        if isinstance(value, list):
            return [self.public(item) for item in value]
        if isinstance(value, dict):
            return {key: self.public(item) for key, item in value.items()}
        return value
