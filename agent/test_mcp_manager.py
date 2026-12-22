
import asyncio

from agent.mcp_client import GenieMCPClient, read_token


async def main():
    token = read_token()
    client = GenieMCPClient(token)

    try:
        await client.connect()

        print("\nTesting view_cart tool...")

        result = await client.call_tool("view_cart")

        for item in result.content:
            if hasattr(item, "text"):
                print(item.text)

        print("\nMCP manager test successful!")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
