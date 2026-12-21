import unittest

from elearning_mcp.policy import ElearningError, MODULES, ORIGIN, ReadOp, branch_for, file_url, form_for


class PolicyTests(unittest.TestCase):
    def test_exact_eight_reads(self):
        self.assertEqual(len(ReadOp), 8)
        for name in ("mod_page_view_page", "mod_forum_view_forum", "mod_assign_save_submission", "core_enrol_get_users_courses"):
            with self.assertRaises(ElearningError):
                form_for(name, {})

    def test_extra_credentials_and_action_parameters_rejected(self):
        for fields in ({"wstoken": "secret"}, {"markasread": 1}, {"action": "view"}):
            with self.assertRaises(ElearningError):
                form_for(ReadOp.SITE, fields)

    def test_contents_never_runs_unfiltered_module_export(self):
        base = {"courseid": 7, "sectionid": None, "module": None}
        form = form_for(ReadOp.CONTENTS, base)
        self.assertEqual(form["options[0][name]"], "excludemodules")
        for module in MODULES:
            form = form_for(ReadOp.CONTENTS, {**base, "module": module})
            self.assertEqual(form["options[0][name]"], "modname")
            self.assertEqual(form["options[0][value]"], module)
        for module in ("quiz", "lti", "customplugin", ""):
            with self.assertRaises(ElearningError):
                form_for(ReadOp.CONTENTS, {**base, "module": module})

    def test_parameter_shapes(self):
        cases = [(ReadOp.SITE, {}), (ReadOp.COURSES, {"userid": 17}),
                 (ReadOp.FORUMS, {"courseid": 7}), (ReadOp.PAGES, {"courseid": 7}),
                 (ReadOp.ASSIGNMENTS, {"courseid": 7}), (ReadOp.POSTS, {"discussionid": 9}),
                 (ReadOp.DISCUSSIONS, {"forumid": 8, "page": 0})]
        for operation, fields in cases:
            self.assertEqual(form_for(operation, fields)["wsfunction"], operation.value)
        for value in (True, "1", -1):
            with self.assertRaises(ElearningError):
                form_for(ReadOp.COURSES, {"userid": value})

    def test_file_route_rejects_external_actions_and_encoding_ambiguity(self):
        base = ORIGIN + "/webservice/pluginfile.php/24/mod_resource/content/1/notes.pdf"
        self.assertEqual(file_url(base + "?forcedownload=1"), base)
        cases = [base.replace("https:", "http:"), base.replace("elearning.auth.gr", "other.invalid"),
                 base + "?token=secret", base + "?offline=1", base + "#fragment",
                 base.replace("mod_resource", "mod_quiz"), base.replace("notes.pdf", ".."),
                 base.replace("notes.pdf", "%2Fetc"), base.replace("notes.pdf", "%252e%252e"),
                 base.replace("notes.pdf", "bad%00name"), ORIGIN + "/mod/resource/view.php?id=1"]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ElearningError):
                file_url(value)
        with self.assertRaises(ElearningError):
            file_url(base, external=True)

    def test_version_gate(self):
        self.assertEqual(branch_for("4.5.6+ (Build: synthetic)"), "4.5")
        for release in (None, "5.1", "4.50", "unknown"):
            with self.assertRaises(ElearningError):
                branch_for(release)
