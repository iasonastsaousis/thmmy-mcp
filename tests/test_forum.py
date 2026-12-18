import unittest
from unittest.mock import patch

from thmmy_mcp import server
from thmmy_mcp.client import BASE, ThmmyError

BOARD = """
<div class="nav">Κυκλώματα</div>
<select id="jumpto">
<option value="#1">Μαθήματα Βασικού Κύκλου</option>
<option value="?board=2.0"> => 2ο Εξάμηνο</option>
<option value="?board=42.0"> ===> Ηλεκτρικά Κυκλώματα Ι</option>
<option value="?board=43.0"> ===> Ηλεκτρικά Κυκλώματα II</option>
<option value="?board=71.0"> ===> ΠΠΣ</option>
<option value="?board=72.0"> =====> Ηλεκτρικά Κυκλώματα I</option>
<option value="#2">Off topic</option>
<option value="?board=83.0"> => Other</option>
<option value="?board=84.0"> ===> Ηλεκτρικά Κυκλώματα I</option>
</select>
<a href="?board=14.0" name="b14">Παλιά θέματα</a>
<a class="navPages" href="?board=42.20">2</a>
<a href="?topic=99.0">sidebar</a>
<table>
<tr><td><img id="stickyicon2"><span id="msg_2"><a href="?topic=11.0">Γενικές Πληροφορίες</a></span></td></tr>
<tr><td><span id="msg_3"><a href="?topic=12.0">Απορίες</a></span>
<small><a href="?topic=12.15">2</a></small></td>
<td><span class="smalltext">May 6, 2025<br>by user</span></td></tr>
</table>
"""


def topic(number, text, footer=""):
    return f"""<table><tr><td><b>user</b></td><td>
    <table><tr><td><div id="subject_{number}">Question</div>
    <div class="smalltext">« <b>Reply #1 on:</b> May 1, 2025, 15:10 »</div>
    </td></tr></table>
    <div class="post">{text}</div></td></tr><tr><td>{footer}
    <div class="signature"><a href="?action=dlattach;attach=1">unrelated</a></div>
    </td></tr></table>"""


PAGES = {
    "board=42.0": BOARD,
    "topic=11.0": topic(1, '<a href="http://thmmy.gr/smf/index.php?action=tpmod;dl=cat34;sesc=secret">Εδώ</a>'),
    "topic=12.0": topic(2, 'Αντίσταση<br>εξόδου', '<a href="?action=dlattach;attach=42">a.pdf</a>'),
    "topic=12.15": (
        '<a class="navPages" href="?topic=12.0">1</a>'
        + topic(3, '<div class="quote">Αντίσταση</div>Άλλο'
                '<a href="https://other.invalid/?dl=cat9">external</a>')
        + topic(4, "Αντίσταση κυκλώματος")
    ),
    "action=tpmod;dl=cat34": """
    <div class="nav"><a href="?action=tpmod;dl=cat3">Parent</a></div>
    <a class="navPages" href="?action=tpmod;dl=cat34;tpstart=10">2</a>
    <a href="?action=tpmod;dl=cat99">Σημειώσεις</a>
    <table><tr><td><b><a href="?action=tpmod;dl=item25">Θέματα</a></b>
    <div class="smalltext">Ιούνιος 2024</div></td></tr></table>""",
    "action=tpmod;dl=cat35": """
    <table><tr class="titlebg"><td>An Error Has Occurred!</td></tr>
    <tr class="windowbg"><td style="padding: 3ex;">You are not allowed</td></tr></table>""",
}


class ForumTests(unittest.TestCase):
    def setUp(self):
        mock = patch.object(server.client, "_fetch", side_effect=lambda q, limit: PAGES[q].encode())
        mock.start()
        self.addCleanup(mock.stop)

    def test_curriculum_and_search(self):
        courses = server.find_courses("κυκλωματα I", 2)["courses"]
        self.assertEqual([c["board_id"] for c in courses], [42, 72])
        self.assertIn("ΠΠΣ", courses[1]["path"])
        self.assertEqual(server.find_courses("ΗΚ", 2)["total"], 3)
        self.assertEqual(server.find_courses("κυκλωματα", 3)["total"], 0)

    def test_board_discovers_resources(self):
        board = server.browse_board(42, query="απορι", include_resources=True)
        self.assertEqual(board["next_offset"], 20)
        self.assertEqual(board["child_boards"][0]["board_id"], 14)
        self.assertEqual(len(board["topics"]), 1)
        self.assertEqual(board["topics"][0]["last_offset"], 15)
        self.assertEqual(board["resources"][0]["category_id"], 34)
        self.assertNotIn("secret", str(board))

    def test_post_context(self):
        post = server.read_topic(12)["posts"][0]
        self.assertEqual(post["author"], "user")
        self.assertEqual(post["date"], "May 1, 2025, 15:10")
        self.assertEqual(post["text"], "Αντίσταση\nεξόδου")
        self.assertEqual(post["url"], BASE + "topic=12.msg2#msg2")
        self.assertEqual([r["file_id"] for r in post["references"]], [42])
        self.assertEqual(post["references"][0]["topic_id"], 12)

    def test_search_does_not_double_count_quotes(self):
        hits = server.search_posts(12, "αντιστασ", 15)
        self.assertEqual(hits["scanned_offsets"], [15, 0])
        self.assertEqual([p["post_id"] for p in hits["matches"]], [4, 2])
        self.assertIsNone(hits["resume_offset"])
        post = server.read_topic(12, 15, True, 3)["posts"][0]
        self.assertIn("Αντίσταση", post["text"])
        self.assertEqual(post["references"], [])

    def test_downloads(self):
        result = server.browse_downloads(34, query="θεμα 2024")
        self.assertEqual(result["next_offset"], 10)
        self.assertEqual([c["category_id"] for c in result["categories"]], [99])
        self.assertEqual(result["files"][0]["file_id"], 25)
        self.assertFalse(result["guest"])
        with self.assertRaisesRegex(ThmmyError, "denied access"):
            server.browse_downloads(35)
