"""Simulate the three requests of a terminal login without sending credentials."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

import requests

from thmmy_mcp import server
from thmmy_mcp.client import BASE, ThmmyError, login, read_cookie


FORM = b"""
<form id="frmLogin" action="index.php?PHPSESSID=example&amp;action=login2" method="post">
<input name="user"><input type="password" name="passwrd">
<input type="hidden" name="hash_passwrd" value="">
</form>
"""
DOWNLOADS = b'<div class="nav"><a href="?action=tpmod;dl=0">Downloads</a></div>'
MEMBER = DOWNLOADS + b'<a href="?action=logout;sesc=test">Logout</a>'


class LoginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "session"
        self.path.write_text("SMF=previous")
        self.path.chmod(0o600)
        self.enterContext(patch.dict(os.environ, {"THMMY_COOKIE_FILE": str(self.path)}))
        self.session = requests.Session()
        self.enterContext(patch("thmmy_mcp.client.requests.Session", return_value=self.session))
        self.send = self.enterContext(patch.object(self.session, "send", side_effect=self.respond))
        self.form = FORM
        self.downloads = MEMBER
        self.post_status = 302

    def respond(self, request, **kwargs):
        self.assertFalse(kwargs["allow_redirects"])
        response = requests.Response()
        response.status_code = 200
        if request.url == BASE + "action=login":
            self.assertNotIn("Cookie", request.headers)
            self.session.cookies.set("PHPSESSID", "first", domain="www.thmmy.gr", path="/smf")
            response._content = self.form
        elif request.url == BASE + "action=login2":
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.headers["Cookie"], "PHPSESSID=first")
            response.status_code = self.post_status
            response.headers["Location"] = "https://other.invalid/"
            self.session.cookies.set("SMF", "new", domain=".thmmy.gr", path="/")
            self.session.cookies.set("unrelated", "value", domain="other.invalid", path="/")
            response._content = b""
        elif request.url == BASE + "action=tpmod;dl":
            self.assertEqual(request.method, "GET")
            self.assertIn("SMF=new", request.headers["Cookie"])
            response._content = self.downloads
        else:
            self.fail("Unexpected request")
        return response

    def test_password_sign_in_from_terminal(self):
        with (
            patch("sys.argv", ["thmmy-mcp", "--login"]),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value=" student "),
            patch("getpass.getpass", return_value=" p&+ί "),
            patch("builtins.print") as output,
        ):
            server.main()
        self.assertEqual(self.send.call_count, 3)
        post = self.send.call_args_list[1].args[0]
        self.assertEqual(parse_qs(post.body, keep_blank_values=True), {
            "user": ["student"], "passwrd": [" p&+ί "], "cookielength": ["43200"], "hash_passwrd": [""],
        })
        self.assertEqual(read_cookie(), "PHPSESSID=first; SMF=new")
        self.assertNotIn("SMF=new", str(output.call_args))
        self.assertNotIn("p&+ί", str(output.call_args))

    def test_failed_login_preserves_previous_session(self):
        self.post_status = 200
        self.downloads = DOWNLOADS + FORM
        with self.assertRaisesRegex(ThmmyError, "did not confirm"):
            login("student", "wrong")
        self.assertEqual(read_cookie(), "SMF=previous")

    def test_missing_login_form_stops_before_post(self):
        self.form = b"<html>Maintenance</html>"
        with self.assertRaisesRegex(ThmmyError, "form unavailable"):
            login("student", "example")
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(read_cookie(), "SMF=previous")

    def test_ambiguous_download_page_is_not_success(self):
        self.downloads = DOWNLOADS
        with self.assertRaisesRegex(ThmmyError, "did not confirm"):
            login("student", "example")
        self.assertEqual(read_cookie(), "SMF=previous")

    def test_network_failure_does_not_print_secrets_or_retry(self):
        self.send.side_effect = requests.RequestException("private data")
        with self.assertRaises(ThmmyError) as error:
            login("student", "example")
        self.assertNotIn("private data", str(error.exception))
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(read_cookie(), "SMF=previous")

    def test_empty_credentials_never_sent(self):
        with self.assertRaises(ThmmyError):
            login(" ", "password")
        self.send.assert_not_called()
