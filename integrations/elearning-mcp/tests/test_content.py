import unittest
import warnings

from elearning_mcp.content import Content, text
from elearning_mcp.policy import ElearningError, ORIGIN, ReadOp
from tests.test_client import FILE_URL, Response, make_client


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.client, self.portal = make_client()
        self.content = Content(self.client)

    def test_course_search_greek_accents_and_only_supported_exports(self):
        self.assertEqual(self.content.list_courses("κυκλωματα")["total"], 1)
        result = self.content.browse_course(7)
        self.assertTrue(result["unsupported_activities_may_be_omitted"])
        exports = [fields for _, fields, _ in self.portal.calls if fields["wsfunction"] == ReadOp.CONTENTS.value]
        self.assertEqual(len(exports), 7)
        self.assertTrue(all(x["options[0][name]"] in ("excludemodules", "modname") for x in exports))
        self.assertNotIn("Do not execute", str(result))
        self.assertIn("Instructions", str(result))

    def test_discovered_file_is_course_bound_and_opaque(self):
        result = self.content.browse_course(7)
        files = [item for row in result["items"] for item in row.get("files", [])]
        self.assertEqual(len(files), 1)
        self.assertNotIn("file_url", files[0])
        with self.content.scope(7):
            self.assertEqual(self.content.resolve_file(7, files[0]["file_handle"])["file_url"], FILE_URL)
            with self.assertRaises(ElearningError):
                self.content.resolve_file(8, files[0]["file_handle"])
        with self.assertRaises(ElearningError):
            self.content.browse_course(8)

    def test_forum_flow_never_marks_read_and_uses_discussion_not_post_id(self):
        self.assertTrue(self.content.list_forums(7)["items"][0]["announcement_forum"])
        threads = self.content.browse_forum(7, 61)
        self.assertEqual(threads["items"][0]["discussion_id"], 81)
        posts = self.content.read_discussion(7, 81)
        self.assertTrue(posts["items"][0]["unread"])
        self.assertIn("Bring a calculator", posts["items"][0]["text"])
        names = [fields["wsfunction"] for _, fields, _ in self.portal.calls]
        self.assertTrue(set(names) <= {x.value for x in ReadOp})
        self.assertFalse(any("view_" in name or "mark_" in name for name in names))

    def test_guessing_forum_or_discussion_does_not_query_it(self):
        for method, args in ((self.content.browse_forum, (7, 61)), (self.content.read_discussion, (7, 81))):
            with self.assertRaises(ElearningError):
                method(*args)
        self.assertFalse(any(fields["wsfunction"] in (ReadOp.DISCUSSIONS.value, ReadOp.POSTS.value) for _, fields, _ in self.portal.calls))

    def test_pages_assignments_and_no_student_work(self):
        result = self.content.read_page(7, 42)
        self.assertEqual(result["text"], "Published page")
        assignments = self.content.list_assignment_instructions(7)
        self.assertEqual(assignments["items"][0]["assignment_id"], 51)
        self.assertTrue(assignments["items"][0]["due_at"].endswith("+00:00"))
        self.assertNotIn("grade", str(assignments))
        self.assertTrue(all(fields["wsfunction"] in {x.value for x in ReadOp} for _, fields, _ in self.portal.calls))

    def test_token_change_and_expired_handles_are_not_reused(self):
        result = self.content.browse_course(7)
        handle = next(item["files"][0]["file_handle"] for item in result["items"] if item.get("files"))
        self.client._loader = lambda: "b" * 32
        with self.content.scope(7), self.assertRaises(ElearningError):
            self.content.resolve_file(7, handle)
        self.content.list_forums(7)
        self.content._clock = lambda: 10**20
        with self.assertRaises(ElearningError):
            self.content.browse_forum(7, 61)

    def test_external_arbitrary_and_token_url_files_are_skipped(self):
        with self.content.scope(7):
            items, skipped = self.content.files([
                {"fileurl": FILE_URL + "?token=secret", "filename": "n.pdf"},
                {"fileurl": ORIGIN + "/mod/quiz/attempt.php?id=1", "filename": "n.pdf"},
                {"fileurl": FILE_URL, "filename": "n.pdf", "isexternalfile": True},
            ], 7, ORIGIN + "/course/view.php?id=7")
        self.assertEqual((items, skipped), ([], 3))

    def test_parser_warnings_do_not_echo_private_source_strings(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.assertIn("example.invalid", text("https://example.invalid/private-source")["text"])
        self.assertEqual(caught, [])
