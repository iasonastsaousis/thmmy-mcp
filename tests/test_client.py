import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from thmmy_mcp.client import BASE, Client, ThmmyError, read_cookie, save_cookie
from thmmy_mcp.materials import inspect_material


@patch("thmmy_mcp.client.time.sleep")
@patch("thmmy_mcp.client.requests.get")
class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cookie = Path(directory.name) / "test-session"
        self.cookie.write_text("SMF=example")
        self.cookie.chmod(0o600)
        env = patch.dict(os.environ, {"THMMY_COOKIE_FILE": str(self.cookie)})
        env.start()
        self.addCleanup(env.stop)

    def test_scoped_request_and_cache(self, get, sleep):
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.is_redirect = False
        response.iter_content.return_value = [b"%PDF-", b"data"]
        self.assertEqual(self.client.material(5, 42), b"%PDF-data")
        self.client.material(5, 42)
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], BASE + "action=dlattach;topic=42.0;attach=5")
        self.assertEqual(get.call_args.kwargs["headers"]["Cookie"], "SMF=example")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.cookie.write_text("SMF=updated")
        self.client.material(5, 42)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.kwargs["headers"]["Cookie"], "SMF=updated")

    def test_invalid_cookie_hidden(self, get, sleep):
        self.cookie.write_text("SMF=secret\nX-Test: secret")
        with self.assertRaises(ThmmyError) as error:
            self.client.material(1)
        self.assertNotIn("secret", str(error.exception))
        get.assert_not_called()

    def test_cookie_setup_is_private(self, get, sleep):
        save_cookie("SMF=updated; other=value")
        self.assertEqual(read_cookie(), "SMF=updated; other=value")
        if os.name == "posix":
            self.assertEqual(self.cookie.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ThmmyError):
            save_cookie("invalid")
        self.assertEqual(read_cookie(), "SMF=updated; other=value")
        get.assert_not_called()

    def test_redirect_html_and_size_errors(self, get, sleep):
        response = get.return_value.__enter__.return_value
        response.status_code = 302
        response.is_redirect = True
        with self.assertRaisesRegex(ThmmyError, "denied"):
            self.client.material(44)
        response.status_code = 200
        response.is_redirect = False
        response.iter_content.return_value = [b"<html>Login</html>"]
        with self.assertRaisesRegex(ThmmyError, "denied"):
            self.client.material(45)
        with self.assertRaisesRegex(ThmmyError, "exceeds"):
            self.client._fetch("topic=3.0", 10)


class MaterialsTests(unittest.TestCase):
    def test_zip_stays_in_memory(self):
        data = BytesIO()
        png = b"\x89PNG\r\n\x1a\nexample"
        with ZipFile(data, "w") as archive:
            archive.writestr("../../scan.png", png)
        meta, image = inspect_material(data.getvalue(), 1, False, None)
        self.assertIsNone(image)
        self.assertEqual(meta["members"][0]["member"], 0)
        _, image = inspect_material(data.getvalue(), 1, False, 0)
        self.assertEqual(image, ("png", png))
        with self.assertRaises(ThmmyError):
            inspect_material(data.getvalue(), 1, False, 1)

    @patch("thmmy_mcp.materials.poppler")
    def test_pdf_scan_fallback_and_page_bounds(self, poppler):
        poppler.side_effect = [b"Pages: 2", b"\n", b"render", b"Pages: 2"]
        meta, image = inspect_material(b"%PDF-1.5", 2, False, None)
        self.assertEqual(meta["pages"], 2)
        self.assertEqual(image, ("png", b"render"))
        with self.assertRaisesRegex(ThmmyError, "1 to 2"):
            inspect_material(b"%PDF-1.5", 3, False, None)
