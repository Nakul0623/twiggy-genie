import asyncio
import json
from urllib.parse import urlsplit

import httpx

from agent.config import MCP_URL
from agent.mcp_client import GenieMCPClient


API_BASE_URL = (
    f"{urlsplit(MCP_URL).scheme}://"
    f"{urlsplit(MCP_URL).netloc}"
)


def parse_result(response):
    for item in response.content:
        if getattr(item, "text", None):
            return json.loads(item.text)
    raise RuntimeError("MCP returned no readable result.")


async def create_token(http, budget):
    profile = {
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": [],
        "budget": budget,
    }

    response = await http.post(
        f"{API_BASE_URL}/api/eval/token",
        json=profile,
    )
    response.raise_for_status()

    return response.json()["access_token"]


async def run_test(name, budget, expected_over_budget):
    print(f"\n{name}: profile budget Rs. {budget}")

    async with httpx.AsyncClient(timeout=30) as http:
        token = await create_token(http, budget)

    client = GenieMCPClient(token)

    try:
        await client.connect()

        restaurants = parse_result(
            await client.call_tool(
                "search_restaurants",
                {"max_price_band": 4},
            )
        )

        if not restaurants.get("success"):
            raise RuntimeError(f"Restaurant search failed: {restaurants}")

        restaurant_list = restaurants.get("restaurants", [])
        if not restaurant_list:
            raise RuntimeError("No restaurants found.")

        selected_restaurant = None
        selected_dish = None

        for restaurant in restaurant_list:
            menu = parse_result(
                await client.call_tool(
                    "get_menu",
                    {"restaurant_id": restaurant["id"]},
                )
            )

            if not menu.get("success"):
                continue

            dishes = menu.get("dishes", [])

            for dish in dishes:
                price = float(dish.get("price", 0))

                if price > 0:
                    selected_restaurant = restaurant
                    selected_dish = dish
                    break

            if selected_dish:
                break

        if not selected_dish:
            raise RuntimeError("No suitable dish found.")

        print(
            f"Selected: {selected_dish.get('name')} "
            f"(Rs. {selected_dish.get('price')})"
        )

        add_result = parse_result(
            await client.call_tool(
                "add_to_cart",
                {
                    "dish_id": selected_dish["id"],
                    "quantity": 1,
                },
            )
        )

        if not add_result.get("success"):
            raise RuntimeError(f"Could not add dish: {add_result}")

        preview = parse_result(
            await client.call_tool("preview_order")
        )

        if not preview.get("success"):
            raise RuntimeError(f"Preview failed: {preview}")

        actual_budget = preview.get("profile_budget")
        total = float(preview["total_amount"])
        over_budget = preview.get("over_profile_budget")

        print(f"Preview total: Rs. {total}")
        print(f"Returned profile budget: Rs. {actual_budget}")
        print(f"Over profile budget: {over_budget}")
        print(f"Confirmation ID returned: {bool(preview.get('confirmation_id'))}")

        if actual_budget != budget:
            raise AssertionError(
                f"Expected budget {budget}, received {actual_budget}"
            )

        if over_budget is not expected_over_budget:
            raise AssertionError(
                f"Expected over_profile_budget={expected_over_budget}, "
                f"received {over_budget}"
            )

        if not preview.get("confirmation_id"):
            raise AssertionError("Preview did not return a confirmation ID.")

        print("PASS")

    finally:
        await client.close()


async def main():
    print("=" * 55)
    print("TWIGGY GENIE - BUDGET PREVIEW TEST")
    print("=" * 55)

    # A single dish should be within this budget.
    await run_test(
        "Normal budget",
        budget=5000,
        expected_over_budget=False,
    )

    # A single dish should exceed this small budget.
    await run_test(
        "Low budget",
        budget=1,
        expected_over_budget=True,
    )

    print("\nAll budget preview tests passed.")


if __name__ == "__main__":
    asyncio.run(main())


