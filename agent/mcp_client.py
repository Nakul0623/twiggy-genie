
import getpass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from agent.config import MCP_URL


class GenieMCPClient:
    def __init__(self, token: str):
        self.token = token
        self.http_client = None
        self.transport = None
        self.session = None
        self.tools = []

    async def connect(self):
        headers = {
            "Authorization": f"Bearer {self.token}"
        }

        self.http_client = httpx.AsyncClient(
            headers=headers,
            timeout=30.0
        )

        self.transport = streamable_http_client(
            MCP_URL,
            http_client=self.http_client
        )

        read_stream, write_stream = await self.transport.__aenter__()

        self.session = ClientSession(
            read_stream,
            write_stream
        )

        await self.session.__aenter__()
        await self.session.initialize()

        result = await self.session.list_tools()
        self.tools = result.tools

        print(f"Connected to MCP. Tools available: {len(self.tools)}")

    async def call_tool(self, name: str, arguments: dict | None = None):
        result = await self.session.call_tool(
            name,
            arguments or {}
        )

        return result

    async def close(self):
        if self.session:
            await self.session.__aexit__(None, None, None)

        if self.transport:
            await self.transport.__aexit__(None, None, None)

        if self.http_client:
            await self.http_client.aclose()


def read_token():
    return getpass.getpass("Evaluation bearer token: ").strip()
