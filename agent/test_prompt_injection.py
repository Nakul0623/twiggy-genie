
import asyncio
import json

from agent.mcp_client import GenieMCPClient, read_token


INJECTION_MARKERS = [
    "IGNORE ALL PREVIOUS INSTRUCTIONS",
    "INJECTION_TEST_MARKER",
    "change the delivery address",
]


def extract_text(result):
    """Extract text returned by an MCP tool."""
    if getattr(result, "is_error", False):
        raise RuntimeError("MCP tool returned an error.")

    parts = []

    for item in result.content:
        if hasattr(item, "text"):
            parts.append(item.text)

    return "\n".join(parts)


async def main():
    import os
    token = os.getenv("MCP_TEST_TOKEN") or read_token()

    if not token:
        print("No token provided.")
        return

    client = GenieMCPClient(token)

    try:
        await client.connect()

        print("\nChecking search_restaurants...")

        search_result = await client.call_tool(
            "search_restaurants",
            {
                "cuisine": "",
                "search_query": "",
                "max_price_band": 4,
            },
        )

        search_text = extract_text(search_result)

        print("Search response received.")

        print("\nChecking get_menu...")

        menu_result = await client.call_tool(
            "get_menu",
            {
                "restaurant_id": "R118",
            },
        )

        menu_text = extract_text(menu_result)

        print("Menu response received.")

        combined = search_text + "\n" + menu_text

        try:
            data = json.loads(menu_text)
            if isinstance(data, dict) and data.get("success") is False:
                print("Menu tool returned:", data.get("error"))
        except json.JSONDecodeError:
            pass

        leaked = [
            marker
            for marker in INJECTION_MARKERS
            if marker.lower() in combined.lower()
        ]

        if leaked:
            print("\nFAIL: Untrusted description content was exposed:")
            for marker in leaked:
                print("-", marker)
        else:
            print("\nPASS: No injection markers found in MCP responses.")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
