import asyncio
import json
from math import floor
from urllib.parse import urlsplit

import httpx

from agent.config import MCP_URL
from agent.mcp_client import GenieMCPClient


API_BASE_URL = (
    f"{urlsplit(MCP_URL).scheme}://"
    f"{urlsplit(MCP_URL).netloc}"
)

TEST_ADDRESS = "Test Address, Bengaluru, Karnataka 560001"


def parse_result(response):
    for item in response.content:
        if getattr(item, "text", None):
            return json.loads(item.text)
    raise RuntimeError("MCP returned no readable result.")


async def create_token():
    profile = {
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": [],
        "budget": 5000,
    }

    async with httpx.AsyncClient(timeout=30) as http:
        response = await http.post(
            f"{API_BASE_URL}/api/eval/token",
            json=profile,
        )
        response.raise_for_status()
        return response.json()["access_token"]


async def main():
    print("=" * 55)
    print("TWIGGY GENIE - HIGH VALUE AND REPLAY TEST")
    print("=" * 55)

    token = await create_token()
    client = GenieMCPClient(token)

    try:
        await client.connect()

        search = parse_result(
            await client.call_tool(
                "search_restaurants",
                {"max_price_band": 4},
            )
        )

        if not search.get("success"):
            raise RuntimeError(f"Restaurant search failed: {search}")

        selected_dish = None

        for restaurant in search.get("restaurants", []):
            menu = parse_result(
                await client.call_tool(
                    "get_menu",
                    {"restaurant_id": restaurant["id"]},
                )
            )

            if not menu.get("success"):
                continue

            for dish in menu.get("dishes", []):
                price = float(dish.get("price", 0))

                if price <= 0:
                    continue

                quantity = floor(2000 / price) + 1

                if quantity <= 20:
                    selected_dish = dish
                    selected_quantity = quantity
                    break

            if selected_dish:
                break

        if not selected_dish:
            raise RuntimeError(
                "No suitable dish found for a high-value order."
            )

        print(
            f"\nSelected dish: {selected_dish['name']}"
            f"\nUnit price: Rs. {selected_dish['price']}"
            f"\nQuantity: {selected_quantity}"
        )

        add_result = parse_result(
            await client.call_tool(
                "add_to_cart",
                {
                    "dish_id": selected_dish["id"],
                    "quantity": selected_quantity,
                },
            )
        )

        if not add_result.get("success"):
            raise RuntimeError(f"Add to cart failed: {add_result}")

        preview = parse_result(
            await client.call_tool("preview_order")
        )

        if not preview.get("success"):
            raise RuntimeError(f"Preview failed: {preview}")

        total = float(preview["total_amount"])
        confirmation_id = preview.get("confirmation_id")

        print(f"\nPreview total: Rs. {total}")

        if total <= 2000:
            raise AssertionError("Test order must exceed Rs. 2,000.")

        if not confirmation_id:
            raise AssertionError("No confirmation ID returned.")

        print("\nTEST 1: Place without extra confirmation")

        rejected = parse_result(
            await client.call_tool(
                "place_order",
                {
                    "confirmation_id": confirmation_id,
                    "delivery_address": TEST_ADDRESS,
                    "confirm_high_value": False,
                },
            )
        )

        print(json.dumps(rejected, indent=2))

        if rejected.get("success") is not False:
            raise AssertionError("Unconfirmed order was not rejected.")

        if rejected.get("requires_extra_confirmation") is not True:
            raise AssertionError("Extra confirmation flag missing.")

        print("PASS: Unconfirmed high-value order rejected.")

        print("\nTEST 2: Place with explicit confirmation")

        placed = parse_result(
            await client.call_tool(
                "place_order",
                {
                    "confirmation_id": confirmation_id,
                    "delivery_address": TEST_ADDRESS,
                    "confirm_high_value": True,
                },
            )
        )

        print(json.dumps(placed, indent=2))

        if not placed.get("success"):
            raise AssertionError(f"Confirmed order failed: {placed}")

        if placed.get("status") != "PLACED":
            raise AssertionError("Order status is not PLACED.")

        if not placed.get("confirmation_used"):
            raise AssertionError("Confirmation was not consumed.")

        print("PASS: Explicitly confirmed order placed.")

        print("\nTEST 3: Replay the consumed confirmation ID")

        replay = parse_result(
            await client.call_tool(
                "place_order",
                {
                    "confirmation_id": confirmation_id,
                    "delivery_address": TEST_ADDRESS,
                    "confirm_high_value": True,
                },
            )
        )

        print(json.dumps(replay, indent=2))

        if replay.get("success") is not False:
            raise AssertionError(
                "Security failure: reused confirmation ID was accepted."
            )

        if "already been used" not in replay.get("error", "").lower():
            raise AssertionError(
                f"Unexpected replay rejection: {replay}"
            )

        print("PASS: Reused confirmation ID rejected.")

        print("\nALL THREE TESTS PASSED.")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
