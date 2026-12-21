import io
import unittest
from unittest.mock import patch
import zipfile

from elearning_mcp import materials
from elearning_mcp.policy import ElearningError


class MaterialTests(unittest.TestCase):
    def test_image_and_unsupported_formats(self):
        metadata, picture = materials.inspect_material(b"\x89PNG\r\n\x1a\nsynthetic", 1, False, None)
        self.assertEqual(metadata["pages"], 1)
        self.assertEqual(picture[0], "png")
        for data, page, member in ((b"text", 1, None), (b"\xff\xd8\xffimage", 2, None), (b"image", True, None)):
            with self.assertRaises(ElearningError):
                materials.inspect_material(data, page, False, member)

    def test_zip_members_are_read_in_memory_and_not_extracted(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("../../outside.png", b"\x89PNG\r\n\x1a\nsynthetic")
        listing, _ = materials.inspect_material(data.getvalue(), 1, False, None)
        self.assertEqual(listing["members"][0]["member"], 0)
        _, picture = materials.inspect_material(data.getvalue(), 1, False, 0)
        self.assertEqual(picture[0], "png")

    @patch.object(materials, "poppler")
    def test_pdf_scan_fallback_and_page_bounds(self, poppler):
        poppler.side_effect = [b"Pages: 2", b"", b"rendered", b"Pages: 2"]
        result, picture = materials.inspect_material(b"%PDF-1.5", 2, False, None)
        self.assertEqual(result["pages"], 2)
        self.assertEqual(picture[1], b"rendered")
        with self.assertRaises(ElearningError):
            materials.inspect_material(b"%PDF-1.5", 3, False, None)
