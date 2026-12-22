
import asyncio
import json

from agent.intent import understand_intent
from agent.mcp_client import GenieMCPClient, read_token


def parse_result(result):
    if result.is_error:
        for item in result.content:
            if hasattr(item, "text"):
                print(item.text)
        return None

    for item in result.content:
        if hasattr(item, "text"):
            try:
                return json.loads(item.text)
            except json.JSONDecodeError:
                print(item.text)

    return None


async def main():
    user_message = "Find vegetarian South Indian food"

    # Step 1: Understand request
    intent = understand_intent(user_message)

    print("\n1. Gemini intent:")
    print(json.dumps(intent, indent=2))

    if intent.get("needs_clarification"):
        print("\nClarification:", intent.get("message"))
        return

    if intent.get("action") != "search_restaurants":
        print("This test currently supports restaurant search.")
        return

    # Step 2: Connect to MCP
    token = read_token()
    mcp = GenieMCPClient(token)

    try:
        await mcp.connect()

        # Step 3: Search restaurants
        print("\n2. Calling MCP: search_restaurants")

        search_result = await mcp.call_tool(
            "search_restaurants",
            {
                "search_query": intent.get("search_query", ""),
                "cuisine": intent.get("cuisine", ""),
                "max_price_band": 4,
            }
        )

        search_data = parse_result(search_result)

        if not search_data or not search_data.get("success"):
            print("Restaurant search failed.")
            return

        restaurants = search_data.get("restaurants", [])

        if not restaurants:
            print("No matching restaurants found.")
            return

        print("\n3. Matching restaurants:")

        for restaurant in restaurants:
            print(
                f"{restaurant['id']} | "
                f"{restaurant['name']} | "
                f"Rating: {restaurant['rating']} | "
                f"ETA: "
                f"{restaurant['delivery_eta']['delivery_eta_minutes']} min"
            )

        # Step 4: Retrieve first restaurant menu
        selected_restaurant = restaurants[0]
        restaurant_id = selected_restaurant["id"]

        print(
            f"\n4. Fetching menu for "
            f"{selected_restaurant['name']}"
        )

        menu_result = await mcp.call_tool(
            "get_menu",
            {"restaurant_id": restaurant_id}
        )

        menu_data = parse_result(menu_result)

        if not menu_data or not menu_data.get("success"):
            print("Menu retrieval failed.")
            return

        dishes = menu_data.get("dishes", [])

        if not dishes:
            print("No eligible dishes available.")
            return

        # Step 5: Display menu
        print("\n5. Available dishes:")

        for dish in dishes:
            print(
                f"{dish['id']} | "
                f"{dish['name']} | "
                f"₹{dish['price']} | "
                f"Spice: {dish['spice_level']} | "
                f"Rating: {dish['rating']}"
            )

        # Step 6: Ask user to select a dish
        dish_ids = {dish["id"] for dish in dishes}

        print("\n6. Select a dish to add to your cart.")

        selected_dish_id = input("Enter dish ID: ").strip()

        if selected_dish_id not in dish_ids:
            print("Invalid dish ID. It is not in this menu.")
            return

        try:
            quantity = int(input("Enter quantity (1-20): ").strip())
        except ValueError:
            print("Quantity must be a number.")
            return

        if not 1 <= quantity <= 20:
            print("Quantity must be between 1 and 20.")
            return

        # Step 7: Add selected dish to cart
        print("\n7. Calling MCP: add_to_cart")

        add_result = await mcp.call_tool(
            "add_to_cart",
            {
                "dish_id": selected_dish_id,
                "quantity": quantity,
            }
        )

        add_data = parse_result(add_result)

        if not add_data or not add_data.get("success"):
            print("\nCould not add dish to cart.")
            return

        print("\n8. Add-to-cart result:")
        print(json.dumps(add_data, indent=2))

        # Step 8: View updated cart
        print("\n9. Calling MCP: view_cart")

        cart_result = await mcp.call_tool("view_cart")
        cart_data = parse_result(cart_result)

        print("\n10. Updated cart:")
        print(json.dumps(cart_data, indent=2))

    except Exception as error:
        print(f"\nAgent flow failed: {error}")

    finally:
        await mcp.close()


if __name__ == "__main__":
    asyncio.run(main())
