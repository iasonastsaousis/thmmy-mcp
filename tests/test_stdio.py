"""Start the real MCP child process with a deterministic offline transport."""

import asyncio
import json
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def tick():
    # Restricted test hosts can block asyncio's socketpair wakeups across threads.
    asyncio.get_running_loop().call_later(0.05, tick)


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_study_session(self):
        tick()
        script = """
import asyncio
from tests.test_forum import PAGES
from tests.test_stdio import tick
from thmmy_mcp import server
server.client._fetch = lambda q, limit: PAGES[q].encode()
async def run():
    tick()
    await server.mcp.run_stdio_async()
asyncio.run(run())
"""
        params = StdioServerParameters(command=sys.executable, args=["-c", script])
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools))
            self.assertEqual(len(tools), 6)
            prompt = await session.get_prompt("study_guide", {"course": "Κυκλώματα"})
            self.assertIn("Κυκλώματα", prompt.messages[0].content.text)
            result = await session.call_tool("browse_board", {"board_id": 42, "include_resources": True})
            self.assertFalse(result.isError)
            self.assertEqual(json.loads(result.content[0].text)["resources"][0]["category_id"], 34)
            denied = await session.call_tool("browse_downloads", {"category_id": 35})
            self.assertTrue(denied.isError)
            self.assertIn("cookie", denied.content[0].text)
            invalid = await session.call_tool("read_material", {"file_id": -1})
            self.assertTrue(invalid.isError)
