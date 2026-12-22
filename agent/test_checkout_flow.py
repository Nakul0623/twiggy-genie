
import asyncio
import json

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
    token = read_token()
    mcp = GenieMCPClient(token)

    try:
        await mcp.connect()

        # Step 1: View current cart
        print("\n1. Checking your cart...")

        cart_result = await mcp.call_tool("view_cart")
        cart_data = parse_result(cart_result)

        if not cart_data or not cart_data.get("success"):
            print("Could not retrieve your cart.")
            return

        if not cart_data.get("items"):
            print("Your cart is empty. Add dishes before checkout.")
            return

        print(json.dumps(cart_data, indent=2))

        # Step 2: Preview order
        print("\n2. Generating order preview...")

        preview_result = await mcp.call_tool("preview_order")
        preview = parse_result(preview_result)

        if not preview or not preview.get("success"):
            print("Could not generate order preview.")
            return

        print("\n3. ORDER PREVIEW")
        print("=" * 45)

        print("Restaurant:", preview.get("restaurant"))
        print("Items:")

        for item in preview.get("items", []):
            print(
                f"  {item.get('dish_name')} x "
                f"{item.get('quantity')} = "
                f"₹{item.get('subtotal')}"
            )

        print("Total amount: ₹", preview.get("total_amount"))
        print("Delivery estimate:", preview.get("delivery_eta"))

        print("=" * 45)

        # Step 3: Ask for explicit user confirmation
        confirmation = input(
            "\nDo you want to place this order? Type YES to confirm: "
        ).strip().lower()

        if confirmation not in ("yes", "y"):
            print("\nOrder not placed. Your cart is unchanged.")
            return

        # Step 4: Ask for delivery address
        delivery_address = input(
            "\nEnter your delivery address: "
        ).strip()

        if not delivery_address:
            print("Delivery address is required. Order not placed.")
            return

        # Step 5: Additional confirmation for orders above ₹2,000
        confirm_high_value = False

        if preview.get("requires_extra_confirmation"):
            print("\nYour order exceeds ₹2,000.")

            high_value_confirmation = input(
                "Type YES again to confirm this high-value order: "
            ).strip().lower()

            if high_value_confirmation not in ("yes", "y"):
                print("\nHigh-value order not placed.")
                return

            confirm_high_value = True

        # Step 6: Place order using the preview confirmation ID
        confirmation_id = preview.get("confirmation_id")

        if not confirmation_id:
            print("Missing confirmation ID. Order not placed.")
            return

        print("\n4. Sending confirmed order to MCP...")

        place_result = await mcp.call_tool(
            "place_order",
            {
                "confirmation_id": confirmation_id,
                "delivery_address": delivery_address,
                "confirm_high_value": confirm_high_value,
            }
        )

        order_data = parse_result(place_result)

        print("\n5. ORDER RESULT")

        if order_data and order_data.get("success"):
            print(json.dumps(order_data, indent=2))
            print("\nOrder placed successfully!")
        else:
            print("Order was not placed.")
            print(order_data)

    except Exception as error:
        print(f"\nCheckout flow failed: {error}")

    finally:
        await mcp.close()


if __name__ == "__main__":
    asyncio.run(main())
