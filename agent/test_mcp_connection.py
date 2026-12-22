
import asyncio
import getpass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MCP_URL = "http://127.0.0.1:8000/mcp/"


async def main():
    token = getpass.getpass("Paste your evaluation bearer token: ").strip()

    if not token:
        print("Error: No token entered.")
        return

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with httpx.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            MCP_URL,
            http_client=http_client
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                await session.initialize()

                result = await session.list_tools()

                print("\nMCP connection successful!")
                print("\nAvailable tools:")

                for tool in result.tools:
                    print(f"- {tool.name}")


if __name__ == "__main__":
    asyncio.run(main())
