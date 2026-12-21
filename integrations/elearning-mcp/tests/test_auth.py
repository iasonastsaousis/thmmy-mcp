import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from elearning_mcp import auth
from elearning_mcp.policy import ElearningError, ORIGIN
from tests.test_client import TOKEN


PASSPORT = "b" * 48


def handoff(passport=PASSPORT):
    marker = hashlib.md5((ORIGIN + passport).encode(), usedforsecurity=False).hexdigest()
    value = marker + ":::" + TOKEN + ":::" + "c" * 64
    return "moodlemobile://token=" + base64.b64encode(value.encode()).decode()


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.playwright = Mock()
        self.browser = self.playwright.chromium.launch.return_value
        self.context = self.browser.new_context.return_value
        self.page = self.context.new_page.return_value
        self.page.url = ORIGIN + "/login/index.php"
        self.page.evaluate.return_value = {"origin": ORIGIN, "pathname": "/my/"}
        self.store = Mock()

    def test_handoff_correlation_and_no_external_scheme(self):
        self.assertEqual(auth.decode_handoff(302, handoff(), PASSPORT), TOKEN)
        for status, value in ((200, handoff()), (302, handoff("wrong")), (302, "https://other.invalid/?token=" + TOKEN),
                              (302, "moodlemobile://token=invalid")):
            with self.assertRaises(ElearningError) as raised:
                auth.decode_handoff(status, value, PASSPORT)
            self.assertNotIn(TOKEN, str(raised.exception))

    @patch.object(auth.secrets, "token_hex", return_value=PASSPORT)
    def test_token_request_has_no_redirect_retry_or_private_token_storage(self, nonce):
        reply = Mock(status=302, headers={"location": handoff()})
        self.context.request.get.return_value = reply
        self.assertEqual(auth.obtain_token(self.context.request), TOKEN)
        call = self.context.request.get.call_args
        self.assertEqual(call.args[0], ORIGIN + "/admin/tool/mobile/launch.php")
        self.assertEqual(call.kwargs["max_redirects"], 0)
        self.assertEqual(call.kwargs["max_retries"], 0)
        self.assertFalse(call.kwargs["ignore_https_errors"])
        reply.dispose.assert_called_once()

    @patch("builtins.input", side_effect=["", "no"])
    def test_no_token_without_separate_confirmation(self, inputs):
        with redirect_stdout(StringIO()), self.assertRaises(ElearningError):
            auth.browser_sign_in(self.playwright, Path("/synthetic/runtime"), self.store)
        self.context.request.get.assert_not_called()
        self.store.save.assert_not_called()
        self.browser.close.assert_called_once()

    @patch("builtins.input", side_effect=["", "yes", "no"])
    @patch.object(auth, "obtain_token", return_value=TOKEN)
    @patch.object(auth, "verify_token", return_value={"authentication": "verified"})
    def test_live_location_overrides_cache_and_storage_has_separate_consent(self, verify, obtain, inputs):
        with redirect_stdout(StringIO()):
            result = auth.browser_sign_in(self.playwright, Path("/synthetic/runtime"), self.store)
        self.assertFalse(result["token_saved"])
        self.page.evaluate.assert_called_once_with(auth.LIVE_LOCATION)
        self.store.save.assert_not_called()
        verify.assert_called_once_with(TOKEN)

    @patch("builtins.input", side_effect=["", "yes", "yes"])
    @patch.object(auth, "obtain_token", return_value=TOKEN)
    @patch.object(auth, "verify_token", return_value={"authentication": "verified"})
    def test_verified_token_can_be_saved_only_after_local_yes(self, verify, obtain, inputs):
        with redirect_stdout(StringIO()):
            result = auth.browser_sign_in(self.playwright, Path("/synthetic/runtime"), self.store)
        self.assertTrue(result["token_saved"])
        self.store.save.assert_called_once_with(TOKEN, confirmed=True)

    @patch("builtins.input", side_effect=["", "yes"])
    @patch.object(auth, "obtain_token", return_value=TOKEN)
    @patch.object(auth, "verify_token", side_effect=ElearningError("Verification failed."))
    def test_failed_verification_preserves_previous_local_credential(self, verify, obtain, inputs):
        with redirect_stdout(StringIO()), self.assertRaises(ElearningError):
            auth.browser_sign_in(self.playwright, Path("/synthetic/runtime"), self.store)
        self.store.save.assert_not_called()
        self.context.close.assert_called_once()

    def test_blank_check_has_no_secret_store_or_portal_access(self):
        result = auth.browser_sign_in(self.playwright, Path("/synthetic/runtime"), self.store, True)
        self.assertFalse(result["university_access_tested"])
        self.page.goto.assert_called_once_with("about:blank", timeout=30000)
        self.page.evaluate.assert_not_called()
        self.context.request.get.assert_not_called()
        self.assertTrue(self.playwright.chromium.launch.call_args.kwargs["chromium_sandbox"])

    def test_runtime_root_is_repository_level_not_nested_integration(self):
        root = auth.repository_root()
        self.assertTrue((root / "thmmy_mcp").is_dir())
        self.assertEqual(auth.scratch_directory(), root / ".tmp")
        auth.check_runtime(root / ".tmp" / (auth.RUNTIME_PREFIX + "x" * 8))
        with self.assertRaises(ElearningError):
            auth.check_runtime(root / "integrations" / "elearning-mcp" / ".tmp" / (auth.RUNTIME_PREFIX + "x" * 8))

    @patch("sys.stdin.isatty", return_value=False)
    def test_normal_auth_refuses_noninteractive_call(self, tty):
        with patch.dict(os.environ, {k: "" for k in ("DEBUG", "PWDEBUG", "CHROME_LOG_FILE", "NODE_OPTIONS")}), redirect_stderr(StringIO()):
            self.assertEqual(auth.main([]), 1)
