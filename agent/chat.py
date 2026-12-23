
import asyncio
import json
import re

from agent.intent import understand_intent
from agent.mcp_client import GenieMCPClient, read_token


def parse_result(result):
    """Convert MCP text content into Python data."""
    if getattr(result, "is_error", False):
        raise RuntimeError("MCP tool returned an error.")

    for item in result.content:
        if hasattr(item, "text"):
            try:
                return json.loads(item.text)
            except (json.JSONDecodeError, TypeError):
                return {"message": item.text}

    return {}


def show_result(data):
    print("\n" + json.dumps(data, indent=2, ensure_ascii=False))


def is_yes(message):
    return message.strip().lower() in {
        "yes", "y", "yeah", "yep", "confirm", "confirm order",
        "haan", "ha", "bilkul", "kar do", "place it"
    }


def is_no(message):
    return message.strip().lower() in {
        "no", "n", "nope", "cancel", "stop", "nahi", "mat karo"
    }


class TwiggyGenie:
    def __init__(self, client):
        self.client = client
        self.history = []

        self.last_dish_id = None
        self.last_restaurant_id = None

        self.known_dish_ids = set()
        self.menu_dishes = {}
        self.cart_items = []

        self.pending_preview = None
        self.pending_replacement = None

    def context(self):
        return "\n".join(self.history[-8:])

    def remember(self, speaker, message):
        self.history.append(f"{speaker}: {message}")
        self.history = self.history[-12:]

    async def call(self, tool_name, arguments=None):
        print(f"\n[Tool call] {tool_name}")

        result = await self.client.call_tool(
            tool_name,
            arguments or {},
        )

        data = parse_result(result)
        show_result(data)

        return data

    def remember_menu(self, data):
        """Cache menu dishes returned by the authenticated MCP server."""
        for dish in data.get("dishes", []):
            dish_id = dish.get("id")

            if dish_id:
                self.known_dish_ids.add(dish_id)
                self.menu_dishes[dish_id] = dish

    def remember_cart(self, data):
        """Cache cart items so replacement requests can identify the old dish."""
        self.cart_items = data.get("items", []) or []

        if data.get("restaurant_id"):
            self.last_restaurant_id = data["restaurant_id"]

        for item in self.cart_items:
            if item.get("restaurant_id"):
                self.last_restaurant_id = item["restaurant_id"]

            dish_id = item.get("dish_id")

            if dish_id:
                self.last_dish_id = dish_id

    async def get_menu(self, restaurant_id):
        """Retrieve and cache the menu for a restaurant."""
        data = await self.call(
            "get_menu",
            {"restaurant_id": restaurant_id},
        )

        if data.get("success"):
            self.last_restaurant_id = restaurant_id
            self.remember_menu(data)

            print("\nMenu retrieved successfully.")

        return data

    async def get_cart(self):
        """Retrieve and cache the current cart."""
        data = await self.call("view_cart")

        if data.get("success"):
            self.remember_cart(data)

        return data

    def resolve_old_cart_item(self, old_dish_id, message):
        """Identify the original dish using cart IDs or its name."""
        if old_dish_id:
            for item in self.cart_items:
                if item.get("dish_id") == old_dish_id:
                    return item

        message_lower = message.lower()

        # Try matching the dish name mentioned by the user.
        matches = []

        for item in self.cart_items:
            name = (
                item.get("dish_name")
                or item.get("name")
                or ""
            )

            if name and name.lower() in message_lower:
                matches.append(item)

        if len(matches) == 1:
            return matches[0]

        # If the cart contains exactly one item, it is unambiguous.
        if len(self.cart_items) == 1:
            return self.cart_items[0]

        return None

    def find_menu_dish(self, dish_reference, message=""):
        """Resolve a replacement using only dishes in the retrieved menu."""
        if dish_reference:
            reference = str(dish_reference).strip().lower()

            for dish_id, dish in self.menu_dishes.items():
                if dish_id.lower() == reference:
                    return dish

                name = dish.get("name", "").strip().lower()

                if name == reference:
                    return dish

        message_lower = message.lower()

        matches = []

        for dish in self.menu_dishes.values():
            name = dish.get("name", "").strip().lower()

            if name and name in message_lower:
                matches.append(dish)

        if len(matches) == 1:
            return matches[0]

        return None

    async def prepare_replacement(
        self,
        message,
        intent,
    ):
        """Find valid alternatives and ask the user to choose."""
        if not self.cart_items:
            cart_data = await self.get_cart()

            if not cart_data.get("success"):
                print("I couldn't retrieve your cart.")
                return

        old_item = self.resolve_old_cart_item(
            intent.get("old_dish_id", ""),
            message,
        )

        if not old_item:
            print(
                "Which item in your cart would you like to replace? "
                "Please provide its dish name or dish ID."
            )
            return

        old_dish_id = old_item.get("dish_id")

        if not old_dish_id:
            print("I couldn't identify the original dish ID.")
            return

        restaurant_id = (
            old_item.get("restaurant_id")
            or self.last_restaurant_id
        )

        if not restaurant_id:
            print(
                "I couldn't identify the restaurant for this cart item. "
                "Please retrieve its restaurant menu first."
            )
            return

        # Load the correct restaurant menu if it is not already cached.
        if not any(
            dish.get("restaurant_id", restaurant_id) == restaurant_id
            for dish in self.menu_dishes.values()
        ):
            menu_data = await self.get_menu(restaurant_id)

            if not menu_data.get("success"):
                print("I couldn't retrieve replacement options.")
                return

        old_dish = self.menu_dishes.get(old_dish_id)

        if not old_dish:
            print(
                "I couldn't find the original dish in the retrieved menu. "
                "Please retrieve the menu again."
            )
            return

        require_less_spicy = bool(
            intent.get("require_less_spicy", False)
        )

        # If the user named a replacement, resolve it from the menu.
        new_dish_reference = intent.get("new_dish_id", "")

        selected_dish = self.find_menu_dish(
            new_dish_reference,
            message,
        )

        if selected_dish:
            await self.execute_replacement(
                old_dish_id,
                selected_dish,
                require_less_spicy,
            )
            return

        old_spice = old_dish.get("spice_level")

        if require_less_spicy and old_spice is None:
            print("I couldn't verify the original dish's spice level.")
            return

        cart_dish_ids = {
            item.get("dish_id")
            for item in self.cart_items
        }

        options = []

        for dish in self.menu_dishes.values():
            dish_id = dish.get("id")

            if not dish_id or dish_id == old_dish_id:
                continue

            # Do not offer a dish already present in the cart.
            if dish_id in cart_dish_ids:
                continue

            if require_less_spicy:
                spice = dish.get("spice_level")

                if spice is None or spice >= old_spice:
                    continue

            options.append(dish)

        if not options:
            if require_less_spicy:
                print(
                    "I couldn't find another dish in this restaurant's "
                    "retrieved menu with a lower spice level."
                )
            else:
                print("No eligible replacement dishes were found.")

            return

        options.sort(
            key=lambda dish: (
                dish.get("spice_level", 99),
                dish.get("price", 999999),
            )
        )

        print("\n========== REPLACEMENT OPTIONS ==========")
        print(
            f"Original dish: "
            f"{old_dish.get('name', old_dish_id)} "
            f"({old_dish_id})"
        )
        print(f"Original spice level: {old_spice}")
        print(
            f"Original quantity: "
            f"{old_item.get('quantity', 1)}"
        )

        for dish in options[:15]:
            print(
                f"\n{dish.get('name')} "
                f"| ID: {dish.get('id')} "
                f"| Spice: {dish.get('spice_level')} "
                f"| Price: ₹{dish.get('price')}"
            )

        print("\n=========================================")
        print("Please enter the replacement dish ID or name.")
        print("Type NO to cancel.")

        self.pending_replacement = {
            "old_dish_id": old_dish_id,
            "require_less_spicy": require_less_spicy,
            "options": options[:15],
        }

    async def handle_replacement_selection(self, message):
        """Handle the user's choice from the displayed alternatives."""
        pending = self.pending_replacement

        if not pending:
            return False

        if is_no(message):
            self.pending_replacement = None
            print("Replacement cancelled. Your cart is unchanged.")
            return True

        reference = message.strip().lower()

        matches = []

        for dish in pending["options"]:
            dish_id = str(dish.get("id", "")).lower()
            dish_name = str(dish.get("name", "")).lower()

            if reference == dish_id or reference == dish_name:
                matches.append(dish)

        # Also allow a unique dish name within the user's message.
        if not matches:
            for dish in pending["options"]:
                dish_name = str(dish.get("name", "")).lower()

                if dish_name and dish_name in reference:
                    matches.append(dish)

        if len(matches) != 1:
            print(
                "I couldn't identify one replacement from the options. "
                "Please enter an exact dish ID or dish name."
            )
            return True

        selected_dish = matches[0]

        self.pending_replacement = None

        await self.execute_replacement(
            pending["old_dish_id"],
            selected_dish,
            pending["require_less_spicy"],
        )

        return True

    async def execute_replacement(
        self,
        old_dish_id,
        new_dish,
        require_less_spicy,
    ):
        """Execute the backend-enforced replacement."""
        new_dish_id = new_dish.get("id")

        if not new_dish_id:
            print("The selected replacement has no valid dish ID.")
            return

        result = await self.call(
            "replace_cart_item",
            {
                "old_dish_id": old_dish_id,
                "new_dish_id": new_dish_id,
                "require_less_spicy": require_less_spicy,
            },
        )

        if result.get("success"):
            self.remember_cart(result)
            self.last_dish_id = new_dish_id

            print(
                "\nReplacement successful! "
                "The backend has preserved the original quantity."
            )
        else:
            print(
                "\nReplacement was not completed: "
                + result.get("error", "Unknown error")
            )

    async def checkout(self):
        """Always preview first, then require explicit confirmation."""
        data = await self.call("preview_order")

        if not data.get("success", False):
            print("I couldn't generate the order preview.")
            return

        confirmation_id = data.get("confirmation_id")

        if not confirmation_id:
            print("No valid confirmation ID was returned. Please try again.")
            return

        self.pending_preview = {
            "confirmation_id": confirmation_id,
            "total_amount": data.get("total_amount", 0),
            "requires_extra_confirmation": data.get(
                "requires_extra_confirmation", False
            ),
        }

        print("\n========== ORDER PREVIEW ==========")
        print(f"Restaurant: {data.get('restaurant', 'Not specified')}")
        print(f"Items: {data.get('items', [])}")
        print(f"Total: ₹{data.get('total_amount', 0)}")
        print(f"Delivery ETA: {data.get('delivery_eta', 'Not available')}")
        print("===================================")
        print("Please type YES to confirm this order.")
        print("Type NO to cancel the checkout.")

    async def handle_confirmation(self, message):
        """Handle confirmation only when a preview is pending."""
        if not self.pending_preview:
            return False

        if is_no(message):
            self.pending_preview = None
            print("Checkout cancelled. Your cart has not been ordered.")
            return True

        if not is_yes(message):
            print(
                "There is an order preview waiting for confirmation. "
                "Type YES to continue or NO to cancel."
            )
            return True

        preview = self.pending_preview
        self.pending_preview = None

        address = input("\nEnter your delivery address: ").strip()

        if not address:
            print("Address is required. Please generate a fresh preview.")
            return True

        confirm_high_value = False

        if preview["requires_extra_confirmation"]:
            print(
                f"\nThis order is worth ₹{preview['total_amount']}. "
                "It exceeds ₹2,000."
            )

            second_confirmation = input(
                "Please type YES again to confirm this high-value order: "
            ).strip()

            if not is_yes(second_confirmation):
                print("High-value order confirmation declined.")
                return True

            confirm_high_value = True

        try:
            result = await self.call(
                "place_order",
                {
                    "confirmation_id": preview["confirmation_id"],
                    "delivery_address": address,
                    "confirm_high_value": confirm_high_value,
                },
            )

            if result.get("success"):
                print(
                    f"\nOrder successfully placed! "
                    f"Order ID: {result.get('order_id')}"
                )
            else:
                print(
                    "\nOrder was not placed: "
                    + result.get("message", "Unknown error")
                )

        except Exception as error:
            print(f"Checkout failed: {error}")

        return True

    async def process_message(self, message):
        # Pending checkout confirmation has priority.
        if self.pending_preview:
            await self.handle_confirmation(message)
            return

        # Pending replacement selection is handled locally.
        if self.pending_replacement:
            await self.handle_replacement_selection(message)
            return

        if is_yes(message):
            print(
                "There is no pending order preview. "
                "I cannot place an order without showing you the preview first."
            )
            return

        if is_no(message):
            print("Okay. No order has been placed.")
            return

        try:
            intent = understand_intent(
                user_message=message,
                context=self.context(),
            )
        except Exception as error:
            print(f"Intent detection failed: {error}")
            print("Please try again in a moment.")
            return

        action = intent.get("action", "clarify")
        print(f"\n[Detected action] {action}")

        self.remember("User", message)

        try:
            if action == "search_restaurants":
                await self.call(
                    "search_restaurants",
                    {
                        "search_query": intent.get("search_query", ""),
                        "cuisine": intent.get("cuisine", ""),
                        "max_price_band": 4,
                    },
                )

                print("\nHere are the restaurant results.")

            elif action == "get_menu":
                restaurant_id = (
                    intent.get("restaurant_id")
                    or self.last_restaurant_id
                )

                if not restaurant_id:
                    print(
                        "Which restaurant would you like to see "
                        "the menu for?"
                    )
                    return

                await self.get_menu(restaurant_id)

            elif action in {"add_to_cart", "set_cart_quantity"}:
                dish_id = (
                    intent.get("dish_id")
                    or self.last_dish_id
                )

                quantity = intent.get("quantity", 1)

                if not dish_id:
                    print(
                        "Please tell me which dish you want to modify. "
                        "You can provide its dish ID from the menu."
                    )
                    return

                if not self.known_dish_ids:
                    print(
                        "Please retrieve a restaurant menu first "
                        "so I can verify the dish ID."
                    )
                    return

                if dish_id not in self.known_dish_ids:
                    print(
                        "I don't recognise that dish from the menu "
                        "we retrieved. Please check its dish ID."
                    )
                    return

                if (
                    not isinstance(quantity, int)
                    or not 1 <= quantity <= 20
                ):
                    print("Quantity must be between 1 and 20.")
                    return

                if action == "set_cart_quantity":
                    tool_name = "set_cart_quantity"
                    print(f"\nSetting final quantity to {quantity}.")
                else:
                    tool_name = "add_to_cart"
                    print(f"\nAdding {quantity} more to your cart.")

                data = await self.call(
                    tool_name,
                    {
                        "dish_id": dish_id,
                        "quantity": quantity,
                    },
                )

                if data.get("success"):
                    self.last_dish_id = dish_id
                    self.remember_cart(data)

                    print("\nCart updated successfully.")

            elif action == "replace_cart_item":
                await self.prepare_replacement(message, intent)

            elif action == "view_cart":
                await self.get_cart()

            elif action in {"preview_order", "place_order"}:
                # Even a place_order intent must go through preview.
                await self.checkout()

            elif action == "track_order":
                order_id = intent.get("order_id")

                if not order_id:
                    print("Please provide your order ID.")
                    return

                await self.call(
                    "track_order",
                    {"order_id": int(order_id)},
                )

            elif action == "cancel_order":
                order_id = intent.get("order_id")

                if not order_id:
                    print("Please provide your order ID.")
                    return

                await self.call(
                    "cancel_order",
                    {"order_id": int(order_id)},
                )

            elif action == "clarify":
                print(
                    intent.get(
                        "message",
                        "Could you clarify what you would like to order?"
                    )
                )

            elif action == "conversation":
                print(
                    intent.get(
                        "message",
                        "How can I help you with your food order?"
                    )
                )

            else:
                print("I couldn't understand that request. Please try again.")

            self.remember("Genie", f"Action: {action}")

        except Exception as error:
            print(f"\nSomething went wrong: {error}")


async def main():
    print("\n====================================")
    print("       WELCOME TO TWIGGY GENIE")
    print("====================================")
    print("Your conversational food ordering assistant.")
    print("Type 'exit' to quit.\n")

    token = read_token()
    client = GenieMCPClient(token)

    try:
        await client.connect()
        genie = TwiggyGenie(client)

        while True:
            message = input("\nYou: ").strip()

            if message.lower() in {"exit", "quit"}:
                print("\nThank you for using Twiggy Genie!")
                break

            if not message:
                continue

            await genie.process_message(message)

    except Exception as error:
        print(f"\nConnection error: {error}")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
