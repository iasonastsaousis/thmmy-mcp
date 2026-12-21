import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from elearning_mcp.auth import scratch_directory


def tick():
    asyncio.get_running_loop().call_later(0.05, tick)


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_exposes_only_ten_read_fetch_tools(self):
        tick()
        script = """
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace
from tests.test_client import make_client
from tests.test_stdio import tick
from elearning_mcp import server
from elearning_mcp.content import Content
from elearning_mcp.downloads import Downloads
server.client.close()
server.client, portal = make_client()
server.content = Content(server.client)
server.downloads = Downloads(Path(sys.argv[1]))
server.store = SimpleNamespace(status=lambda: {'backend': 'SecretService', 'available': True, 'unlocked': True})
async def run():
    tick()
    await server.mcp.run_stdio_async()
asyncio.run(run())
"""
        with tempfile.TemporaryDirectory(prefix="es-", dir=scratch_directory()) as name:
            destination = Path(name) / "downloads"
            source = Path(__file__).resolve().parents[1] / "src"
            params = StdioServerParameters(command=sys.executable, args=["-c", script, str(destination)],
                                           env={"PYTHONPATH": str(source), "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": name})
            async with stdio_client(params) as streams, ClientSession(*streams) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                expected = {"connection_status", "list_courses", "browse_course", "list_forums", "browse_forum",
                            "read_discussion", "read_page", "list_assignment_instructions", "read_material", "fetch_files"}
                self.assertEqual({tool.name for tool in tools}, expected)
                for tool in tools:
                    self.assertFalse(tool.annotations.destructiveHint)
                    self.assertEqual(tool.annotations.readOnlyHint, tool.name != "fetch_files")
                result = await session.call_tool("list_courses", {"query": "κυκλωματα"})
                self.assertFalse(result.isError)
                self.assertEqual(json.loads(result.content[0].text)["total"], 1)
                denied = await session.call_tool("browse_forum", {"course_id": 7, "forum_id": 999})
                self.assertTrue(denied.isError)
                bad_id = await session.call_tool("browse_course", {"course_id": -1})
                self.assertTrue(bad_id.isError)
                boolean_id = await session.call_tool("browse_course", {"course_id": True})
                self.assertTrue(boolean_id.isError)
                status = await session.call_tool("connection_status", {})
                self.assertTrue(json.loads(status.content[0].text)["no_portal_request"])
                listing = await session.call_tool("browse_course", {"course_id": 7})
                data = json.loads(listing.content[0].text)
                handle = next(item["files"][0]["file_handle"] for item in data["items"] if item.get("files"))
                fetched = await session.call_tool("fetch_files", {"course_id": 7, "file_handles": [handle]})
                self.assertFalse(fetched.isError)
                saved = json.loads(fetched.content[0].text)["files"][0]
                self.assertTrue(saved["handoff_ready"])
                self.assertTrue(Path(saved["local_path"]).is_relative_to(destination))
                self.assertTrue(Path(saved["provenance_path"]).is_file())
