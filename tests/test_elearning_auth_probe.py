"""Offline AUTh authentication-probe tests; all account data is synthetic."""

import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import elearning_auth_probe as probe


TOKEN = "a" * 32
PASSPORT = "b" * 48
PRIVATE = "c" * 64


def handoff(passport=PASSPORT, token=TOKEN, private=None):
    marker = hashlib.md5((probe.ORIGIN + passport).encode(), usedforsecurity=False).hexdigest()
    value = f"{marker}:::{token}"
    if private is not None:
        value += ":::" + private
    return "moodlemobile://token=" + base64.b64encode(value.encode()).decode()


def response(payload=None, status=200, location="", raw=None):
    result = Mock()
    result.status = status
    result.headers = {"location": location}
    result.body.return_value = json.dumps(payload).encode() if raw is None else raw
    return result


def site_info(**overrides):
    return {
        "siteurl": probe.ORIGIN, "userid": 17, "username": "synthetic-account",
        "fullname": "Synthetic identity", "userprivateaccesskey": "never-print-this-key",
        "downloadfiles": 1,
        "functions": [{"name": name} for name in (
            probe.SITE_INFO, probe.COURSES, "core_course_get_contents", "mod_assign_get_assignments",
            "mod_forum_get_forum_discussions_paginated",
        )],
        **overrides,
    }


class HandoffTests(unittest.TestCase):
    def test_valid_handoff_discards_private_token(self):
        self.assertEqual(probe.decode_handoff(302, handoff(private=PRIVATE), PASSPORT), TOKEN)
        self.assertEqual(probe.decode_handoff(303, handoff(), PASSPORT), TOKEN)

    def test_rejects_unexpected_responses_without_echoing_them(self):
        cases = [
            (200, handoff()), (401, handoff()),
            (302, "https://other.invalid/?token=" + TOKEN),
            (302, "customapp://token=" + TOKEN),
            (302, "moodlemobile://token=invalid"),
            (302, "moodlemobile://token=////"),
            (302, handoff(passport="wrong-run")),
            (302, handoff(token="wrong-token")),
            (302, handoff() + "&extra=" + PRIVATE),
            (302, "x" * 4097), (302, None),
        ]
        for status, location in cases:
            with self.subTest(status=status, location_type=type(location).__name__):
                with self.assertRaises(probe.ProbeError) as raised:
                    probe.decode_handoff(status, location, PASSPORT)
                self.assertNotIn(TOKEN, str(raised.exception))
                self.assertNotIn(PRIVATE, str(raised.exception))

    @patch.object(probe.secrets, "token_hex", return_value=PASSPORT)
    def test_token_request_uses_fixed_endpoint_and_never_follows_redirects(self, nonce):
        api = Mock()
        reply = response(status=302, location=handoff())
        api.get.return_value = reply
        self.assertEqual(probe.obtain_token(api), TOKEN)
        api.get.assert_called_once_with(
            probe.LAUNCH_URL,
            params={"service": "moodle_mobile_app", "passport": PASSPORT, "urlscheme": "moodlemobile"},
            max_redirects=0, max_retries=0, timeout=probe.TIMEOUT_MS, ignore_https_errors=False,
        )
        reply.dispose.assert_called_once()
        api.post.assert_not_called()

    def test_denied_token_response_is_disposed(self):
        api = Mock()
        reply = response(status=403)
        api.get.return_value = reply
        with self.assertRaises(probe.ProbeError):
            probe.obtain_token(api)
        reply.dispose.assert_called_once()
        api.get.assert_called_once()


class ReadApiTests(unittest.TestCase):
    def test_exact_read_operations_and_secret_in_post_body_only(self):
        api = Mock()
        api.post.return_value = response({})
        probe.read_api(api, TOKEN, probe.SITE_INFO)
        probe.read_api(api, TOKEN, probe.COURSES, 17)
        for call, function in zip(api.post.call_args_list, (probe.SITE_INFO, probe.COURSES)):
            self.assertEqual(call.args, (probe.REST_URL,))
            self.assertNotIn(TOKEN, call.args[0])
            self.assertEqual(call.kwargs["form"]["wstoken"], TOKEN)
            self.assertEqual(call.kwargs["form"]["wsfunction"], function)
            self.assertEqual(call.kwargs["max_redirects"], 0)
            self.assertEqual(call.kwargs["max_retries"], 0)
            self.assertFalse(call.kwargs["ignore_https_errors"])
        self.assertEqual(api.post.call_args.kwargs["form"]["userid"], "17")
        api.get.assert_not_called()

    def test_rejects_write_functions_and_invalid_arguments_before_network(self):
        api = Mock()
        for function, user_id in (
            ("mod_assign_save_submission", None), (probe.SITE_INFO, 17),
            (probe.COURSES, None), (probe.COURSES, 0), (probe.COURSES, True),
            (probe.COURSES, "17"),
        ):
            with self.subTest(function=function, user_id=user_id):
                with self.assertRaises(probe.ProbeError):
                    probe.read_api(api, TOKEN, function, user_id)
        api.post.assert_not_called()

    def test_rejects_redirects_errors_html_and_oversized_bodies_without_leaking(self):
        replies = [
            response(status=302, location="https://other.invalid/" + TOKEN),
            response({"exception": "denied", "message": PRIVATE, "debuginfo": TOKEN}),
            response({"errorcode": "accessdenied", "message": PRIVATE}),
            response(raw=("<html>" + TOKEN).encode()),
            response(raw=b"x" * (probe.MAX_RESPONSE + 1)),
        ]
        for reply in replies:
            with self.subTest(status=reply.status):
                api = Mock()
                api.post.return_value = reply
                with self.assertRaises(probe.ProbeError) as raised:
                    probe.read_api(api, TOKEN, probe.SITE_INFO)
                self.assertNotIn(TOKEN, str(raised.exception))
                self.assertNotIn(PRIVATE, str(raised.exception))
                reply.dispose.assert_called_once()
                api.post.assert_called_once()


class AccessTests(unittest.TestCase):
    def test_summary_excludes_identities_names_and_keys(self):
        api = Mock()
        api.post.side_effect = [response(site_info()), response([{"id": 3, "fullname": "Private course"}])]
        summary = probe.probe_access(api, TOKEN)
        self.assertEqual(summary["course_count"], 1)
        self.assertTrue(summary["advertised_only"]["course_contents"])
        self.assertTrue(summary["advertised_only"]["forum_discussions"])
        self.assertFalse(summary["advertised_only"]["forum_posts"])
        self.assertFalse(summary["token_saved"])
        output = json.dumps(summary)
        for private in (TOKEN, PRIVATE, "synthetic-account", "Synthetic identity", "Private course", "never-print-this-key"):
            self.assertNotIn(private, output)
        self.assertEqual([call.kwargs["form"]["wsfunction"] for call in api.post.call_args_list], [probe.SITE_INFO, probe.COURSES])
        self.assertEqual(api.post.call_args.kwargs["form"]["userid"], "17")

    def test_valid_empty_course_list_is_success(self):
        api = Mock()
        api.post.side_effect = [response(site_info(downloadfiles=0)), response([])]
        summary = probe.probe_access(api, TOKEN)
        self.assertEqual(summary["course_count"], 0)
        self.assertFalse(summary["advertised_only"]["file_downloads"])

    def test_invalid_identity_or_metadata_stops_before_courses(self):
        overrides = [
            {"siteurl": "https://other.invalid"}, {"userid": 0}, {"userid": True},
            {"username": "guest"}, {"username": ""}, {"functions": []},
            {"functions": [{"name": 1}]}, {"functions": None}, {"downloadfiles": True},
            {"downloadfiles": "1"},
        ]
        for values in overrides:
            with self.subTest(fields=list(values)):
                api = Mock()
                api.post.return_value = response(site_info(**values))
                with self.assertRaises(probe.ProbeError):
                    probe.probe_access(api, TOKEN)
                api.post.assert_called_once()

    def test_invalid_course_lists_fail(self):
        for courses in ({}, [{}], [{"id": True}], [{"id": 0}], ["private"]):
            with self.subTest(payload_type=type(courses).__name__):
                api = Mock()
                api.post.side_effect = [response(site_info()), response(courses)]
                with self.assertRaises(probe.ProbeError):
                    probe.probe_access(api, TOKEN)


class RuntimePathTests(unittest.TestCase):
    def test_short_prefix_avoids_original_project_path_failure(self):
        scratch = Path("/" + "x" * 46)
        probe.check_runtime_path(scratch / (probe.RUNTIME_PREFIX + "x" * 8))
        with self.assertRaises(probe.ProbeError):
            probe.check_runtime_path(scratch / ("elearning-auth-run-" + "x" * 8))

    def test_exact_byte_limit_and_one_byte_over(self):
        length = probe.MAX_SOCKET_PATH_BYTES - len(os.fsencode(probe.CHROMIUM_SOCKET_SUFFIX))
        runtime = Path("/" + "x" * (length - 1))
        probe.check_runtime_path(runtime)
        with self.assertRaises(probe.ProbeError):
            probe.check_runtime_path(Path(str(runtime) + "x"))

    def test_multibyte_paths_are_measured_in_bytes_not_characters(self):
        runtime = Path("/" + "é" * 40)
        self.assertLess(len(str(runtime) + probe.CHROMIUM_SOCKET_SUFFIX), probe.MAX_SOCKET_PATH_BYTES)
        with self.assertRaises(probe.ProbeError):
            probe.check_runtime_path(runtime)

    def test_relative_paths_cannot_underestimate_actual_socket_length(self):
        with self.assertRaises(probe.ProbeError):
            probe.check_runtime_path(Path("relative"))


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.playwright = Mock()
        self.browser = self.playwright.chromium.launch.return_value
        self.context = self.browser.new_context.return_value
        self.page = self.context.new_page.return_value
        self.page.url = probe.ORIGIN + "/login/index.php"
        self.page.evaluate.return_value = {"origin": probe.ORIGIN, "pathname": "/my/"}

    def test_overlong_path_stops_before_browser_launch_without_echoing_path(self):
        runtime = Path("/" + "private-local-directory-" * 8)
        with self.assertRaises(probe.ProbeError) as raised:
            probe.browser_session(self.playwright, runtime, True)
        self.playwright.chromium.launch.assert_not_called()
        self.assertNotIn(str(runtime), str(raised.exception))

    def test_smoke_test_has_no_login_or_account_requests(self):
        result = probe.browser_session(self.playwright, Path("/synthetic/runtime"), True)
        self.assertFalse(result["network_tested"])
        self.assertTrue(self.playwright.chromium.launch.call_args.kwargs["chromium_sandbox"])
        self.assertFalse(self.playwright.chromium.launch.call_args.kwargs["headless"])
        self.page.goto.assert_called_once_with("about:blank", timeout=probe.TIMEOUT_MS)
        self.page.evaluate.assert_not_called()
        self.context.request.get.assert_not_called()
        self.context.request.post.assert_not_called()
        self.context.close.assert_called_once()
        self.browser.close.assert_called_once()

    @patch("builtins.input", side_effect=["", "no"])
    def test_refusal_prevents_token_request_and_closes_only_own_browser(self, inputs):
        with redirect_stdout(StringIO()), self.assertRaises(probe.ProbeError):
            probe.browser_session(self.playwright, Path("/synthetic/runtime"), False)
        self.context.request.get.assert_not_called()
        self.context.request.post.assert_not_called()
        self.context.close.assert_called_once()
        self.browser.close.assert_called_once()

    @patch("builtins.input", return_value="")
    def test_unexpected_browser_destination_stops_before_confirmation(self, inputs):
        self.page.url = probe.ORIGIN + "/my/"
        for current in (
            {"origin": "https://other.invalid", "pathname": "/my/"},
            {"origin": "http://elearning.auth.gr", "pathname": "/my/"},
            {"origin": probe.ORIGIN, "pathname": "/login/index.php"},
            {"origin": probe.ORIGIN, "pathname": "/auth/saml2/login.php"},
        ):
            with self.subTest(current=current):
                self.page.evaluate.return_value = current
                with redirect_stdout(StringIO()), self.assertRaises(probe.ProbeError):
                    probe.browser_session(self.playwright, Path("/synthetic/runtime"), False)
        self.context.request.get.assert_not_called()

    @patch("builtins.input", return_value="")
    def test_malformed_live_location_stops_before_token_confirmation(self, inputs):
        for current in (None, "unexpected", {}, {"origin": probe.ORIGIN, "pathname": None},
                        {"origin": probe.ORIGIN, "pathname": "relative"}):
            with self.subTest(value_type=type(current).__name__):
                self.page.evaluate.return_value = current
                with redirect_stdout(StringIO()), self.assertRaises(probe.ProbeError):
                    probe.browser_session(self.playwright, Path("/synthetic/runtime"), False)
        self.context.request.get.assert_not_called()
        self.context.request.post.assert_not_called()

    @patch("builtins.input", return_value="")
    def test_failed_live_location_read_closes_browser_without_token_access(self, inputs):
        self.page.evaluate.side_effect = RuntimeError("synthetic navigation failure")
        with redirect_stdout(StringIO()), self.assertRaises(RuntimeError):
            probe.browser_session(self.playwright, Path("/synthetic/runtime"), False)
        self.context.request.get.assert_not_called()
        self.context.request.post.assert_not_called()
        self.context.close.assert_called_once()
        self.browser.close.assert_called_once()

    @patch("builtins.input", side_effect=["", "yes"])
    @patch.object(probe, "obtain_token", return_value=TOKEN)
    @patch.object(probe, "probe_access", return_value={"authentication": "verified"})
    def test_live_location_overrides_stale_login_url_and_retains_confirmation(self, access, obtain, inputs):
        with redirect_stdout(StringIO()):
            result = probe.browser_session(self.playwright, Path("/synthetic/runtime"), False)
        self.assertEqual(result, {"authentication": "verified"})
        self.assertEqual(self.page.url, probe.ORIGIN + "/login/index.php")
        self.page.evaluate.assert_called_once_with(
            "() => ({origin: window.location.origin, pathname: window.location.pathname})"
        )
        self.assertEqual(inputs.call_count, 2)
        obtain.assert_called_once_with(self.context.request)
        access.assert_called_once_with(self.context.request, TOKEN)
        self.assertFalse(self.browser.new_context.call_args.kwargs["accept_downloads"])
        self.assertFalse(self.browser.new_context.call_args.kwargs["ignore_https_errors"])

    def test_browser_is_closed_if_context_creation_fails(self):
        self.browser.new_context.side_effect = RuntimeError(TOKEN)
        with self.assertRaises(RuntimeError):
            probe.browser_session(self.playwright, Path("/synthetic/runtime"), True)
        self.browser.close.assert_called_once()


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {key: "" for key in ("DEBUG", "PWDEBUG", "CHROME_LOG_FILE", "NODE_OPTIONS")}))

    def test_noninteractive_account_test_never_starts_browser(self):
        with patch("sys.stdin.isatty", return_value=False), redirect_stderr(StringIO()) as output:
            self.assertEqual(probe.main([]), 1)
        self.assertIn("interactive", output.getvalue())

    def test_unknown_arguments_are_not_echoed(self):
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(probe.main([TOKEN]), 2)
        self.assertNotIn(TOKEN, output.getvalue())

    def test_debug_mode_is_refused_before_any_account_activity(self):
        with patch.dict(os.environ, {"DEBUG": "pw:api"}), redirect_stderr(StringIO()) as output:
            self.assertEqual(probe.main(["--check-browser"]), 1)
        self.assertIn("debug", output.getvalue())

    @patch.object(probe, "scratch_directory", side_effect=RuntimeError(TOKEN + PRIVATE))
    def test_library_exceptions_are_never_printed(self, scratch):
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(probe.main(["--check-browser"]), 1)
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn(PRIVATE, output.getvalue())

    @patch.object(probe, "scratch_directory", side_effect=KeyboardInterrupt)
    def test_cancellation_has_no_traceback(self, scratch):
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(probe.main(["--check-browser"]), 130)
        self.assertNotIn("Traceback", output.getvalue())

    def test_browser_installation_must_remain_inside_project_scratch(self):
        with tempfile.TemporaryDirectory(prefix="elearning-auth-test-", dir=probe.scratch_directory()) as name:
            scratch = Path(name)
            browsers = scratch / "browsers"
            browsers.mkdir()
            with patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": str(browsers)}):
                probe.check_browser_directory(scratch)
            for value in ("", name, str(scratch.parent)):
                with self.subTest(value_type="path"), patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": value}):
                    with self.assertRaises(probe.ProbeError):
                        probe.check_browser_directory(scratch)
