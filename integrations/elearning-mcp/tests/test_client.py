"""Synthetic portal transport shared by offline tests; never contacts a real site."""

import copy
import json
import unittest
from unittest.mock import Mock, patch

import requests

from elearning_mcp.client import Client
from elearning_mcp.policy import ElearningError, ORIGIN, REST_URL, ReadOp


TOKEN = "a" * 32
FILE_URL = ORIGIN + "/webservice/pluginfile.php/24/mod_resource/content/1/notes.pdf"
FILE_BYTES = b"%PDF-1.5\nsynthetic"


class Response:
    def __init__(self, value=None, *, status=200, raw=None, mime="application/json"):
        self.data = json.dumps(value).encode() if raw is None else raw
        self.status_code, self.is_redirect = status, 300 <= status < 400
        self.headers = {"Content-Type": mime}
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def iter_content(self, size):
        yield self.data


class Portal:
    def __init__(self):
        self.calls = []
        self.headers, self.cookies = {}, Mock()
        self.trust_env = True
        self.reply_override = None
        self.release = "4.5.6+ (Build: synthetic)"
        self.course_ids = [7]
        self.closed = False

    def close(self):
        self.closed = True

    def post(self, url, *, data, **options):
        self.calls.append((url, dict(data), options))
        if self.reply_override is not None:
            return self.reply_override(url, data)
        if url != REST_URL:
            return Response(raw=FILE_BYTES, mime="application/pdf")
        operation = data["wsfunction"]
        if operation == ReadOp.SITE.value:
            value = {"siteurl": ORIGIN, "username": "synthetic-account", "userid": 17,
                     "fullname": "Synthetic identity", "userprivateaccesskey": "never-print-private-key",
                     "functions": [{"name": item.value} for item in ReadOp],
                     "release": self.release, "downloadfiles": 1}
        elif operation == ReadOp.COURSES.value:
            value = [{"id": i, "fullname": "Ηλεκτρικά Κυκλώματα", "shortname": "SYN"} for i in self.course_ids]
        elif operation == ReadOp.CONTENTS.value:
            section = {"id": 10, "name": "Section", "summary": "<p>Published syllabus</p>"}
            if data.get("options[0][name]") == "excludemodules":
                value = [section]
            else:
                module = data["options[0][value]"]
                contents = [{"type": "file", "fileurl": FILE_URL, "filename": "notes.pdf",
                             "filesize": len(FILE_BYTES), "mimetype": "application/pdf", "timemodified": 1,
                             "isexternalfile": False}] if module == "resource" else []
                value = [{**section, "modules": [{"id": 31, "instance": 21, "modname": module,
                          "name": "Material", "description": "<form>Do not execute</form><p>Instructions</p>",
                          "contents": contents}]}]
        elif operation == ReadOp.FORUMS.value:
            value = [{"id": 61, "course": 7, "type": "news", "name": "Announcements", "intro": "Published news"}]
        elif operation == ReadOp.DISCUSSIONS.value:
            value = {"discussions": [{"id": 91, "discussion": 81, "name": "Exam instructions",
                     "message": "<p>Read chapters 1-3</p>", "userfullname": "Synthetic instructor",
                     "created": 1, "timemodified": 2, "numunread": 2}], "warnings": []}
        elif operation == ReadOp.POSTS.value:
            value = {"courseid": 7, "forumid": 61, "posts": [{"id": 91, "discussionid": 81,
                     "subject": "Exam instructions", "message": "<p>Bring a calculator</p>",
                     "author": {"fullname": "Synthetic instructor"}, "timecreated": 1, "timemodified": 2,
                     "unread": True}], "warnings": []}
        elif operation == ReadOp.PAGES.value:
            value = {"pages": [{"id": 42, "course": 7, "coursemodule": 32, "name": "Syllabus",
                     "content": "<script>bad()</script><p>Published page</p>", "contentfiles": [], "timemodified": 2}],
                     "warnings": []}
        elif operation == ReadOp.ASSIGNMENTS.value:
            value = {"courses": [{"id": 7, "assignments": [{"id": 51, "cmid": 33, "name": "Problem set",
                     "intro": "<p>Write an explanation</p>", "activity": "Published exercise",
                     "duedate": 2000000000, "cutoffdate": 2000000100, "timemodified": 2,
                     "introfiles": [], "introattachments": [], "activityattachments": []}]}], "warnings": []}
        else:
            raise AssertionError("Non-allowlisted operation reached the synthetic transport")
        return Response(copy.deepcopy(value))


def make_client(portal=None, **options):
    portal = portal or Portal()
    return Client(lambda: TOKEN, session=portal, interval=0, **options), portal


class ClientTests(unittest.TestCase):
    def test_authentication_scope_and_fixed_read_routes(self):
        client, portal = make_client()
        with client.account(content=True) as account:
            self.assertEqual(account.user_id, 17)
            self.assertEqual(client.courses()[0]["id"], 7)
            self.assertEqual(client.file(FILE_URL), FILE_BYTES)
        self.assertFalse(portal.trust_env)
        for url, fields, options in portal.calls:
            self.assertTrue(url.startswith(ORIGIN + "/"))
            self.assertNotIn(TOKEN, url)
            self.assertFalse(options["allow_redirects"])
            self.assertTrue(options["verify"])
            self.assertEqual(fields.get("wstoken", fields.get("token")), TOKEN)
        self.assertEqual(portal.calls[1][1]["userid"], "17")

    def test_no_scope_and_forbidden_operation_make_no_request(self):
        client, portal = make_client()
        for operation, parameters in ((ReadOp.SITE, {}), ("mod_page_view_page", {}), (ReadOp.SITE, {"action": "write"})):
            with self.assertRaises(ElearningError):
                client.read(operation, **parameters)
        self.assertEqual(portal.calls, [])

    def test_cache_and_credential_generation(self):
        client, portal = make_client()
        with client.account():
            client.courses()
            client.courses()
        self.assertEqual(len(portal.calls), 2)
        client._loader = lambda: "b" * 32
        with client.account():
            client.courses()
        self.assertEqual(client.generation, 2)
        self.assertEqual(len(portal.calls), 4)

    def test_unreviewed_version_stops_before_content(self):
        client, portal = make_client()
        portal.release = "5.1"
        with self.assertRaises(ElearningError), client.account(content=True):
            self.fail("Unreviewed version was enabled")
        self.assertEqual([x[1]["wsfunction"] for x in portal.calls], [ReadOp.SITE.value])

    def test_redirect_rate_limit_api_error_and_size_fail_without_retry(self):
        for reply in (Response(status=302), Response(status=429), Response(status=403),
                      Response({"exception": "denied", "message": TOKEN}), Response(raw=b"html")):
            client, portal = make_client()
            portal.reply_override = lambda u, d, reply=reply: reply
            with self.assertRaises(ElearningError) as raised, client.account():
                pass
            self.assertNotIn(TOKEN, str(raised.exception))
            self.assertEqual(len(portal.calls), 1)
            self.assertTrue(reply.closed)

    def test_network_exception_and_public_results_never_echo_credentials(self):
        client, portal = make_client()
        def fail(url, data):
            raise requests.RequestException(TOKEN)
        portal.reply_override = fail
        with self.assertRaises(ElearningError) as raised, client.account():
            pass
        self.assertNotIn(TOKEN, str(raised.exception))
        self.assertNotIn(TOKEN, json.dumps(client.public({"value": TOKEN, "url": "https://example.invalid/?token=" + TOKEN})))

    def test_file_route_rejected_before_fetch(self):
        client, portal = make_client()
        with client.account(content=True):
            before = len(portal.calls)
            for url in (ORIGIN + "/mod/resource/view.php?id=1", FILE_URL + "?offline=1", FILE_URL.replace("auth.gr", "invalid")):
                with self.assertRaises(ElearningError):
                    client.file(url)
            self.assertEqual(len(portal.calls), before)

    def test_file_html_and_size_rejected(self):
        client, portal = make_client()
        with client.account(content=True):
            portal.reply_override = lambda u, d: Response(raw=b"<html>login</html>", mime="text/html")
            with self.assertRaises(ElearningError):
                client.file(FILE_URL)
            portal.reply_override = lambda u, d: Response(raw=b"12345", mime="application/pdf")
            with self.assertRaises(ElearningError):
                client.file(FILE_URL, limit=4)

    def test_request_spacing_includes_authentication_and_file_reads(self):
        portal = Portal()
        now, waits = [0.0], []
        def wait(delay):
            waits.append(delay)
            now[0] += delay
        client = Client(lambda: TOKEN, session=portal, clock=lambda: now[0], sleep=wait)
        with client.account():
            client.courses()
            client.file(FILE_URL)
        self.assertEqual(waits, [0.0, 1.0, 1.0])

    def test_json_response_bound_uses_actual_bytes(self):
        client, portal = make_client()
        with patch("elearning_mcp.client.MAX_JSON", 16), self.assertRaises(ElearningError), client.account():
            pass
        self.assertEqual(len(portal.calls), 1)
