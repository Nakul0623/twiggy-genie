
import asyncio
import json
from dataclasses import dataclass, field

from agent.intent import understand_intent
from agent.chat import parse_result, is_yes, is_no
from agent.mcp_client import GenieMCPClient


@dataclass
class WebGenieSession:
    history: list = field(default_factory=list)
    last_dish_id: str | None = None
    last_restaurant_id: str | None = None
    known_dish_ids: set = field(default_factory=set)
    menu_dishes: dict = field(default_factory=dict)
    cart_items: list = field(default_factory=list)
    pending_preview: dict | None = None
    pending_address: dict | None = None
    pending_replacement: dict | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def context(self):
        return "\n".join(self.history[-8:])

    def remember(self, speaker, message):
        self.history.append(f"{speaker}: {message}")
        self.history = self.history[-12:]

    def remember_menu(self, data):
        for dish in data.get("dishes", []):
            dish_id = dish.get("id")
            if dish_id:
                self.known_dish_ids.add(dish_id)
                self.menu_dishes[dish_id] = dish

    def remember_cart(self, data):
        self.cart_items = data.get("items", []) or []

        if data.get("restaurant_id"):
            self.last_restaurant_id = data["restaurant_id"]

        for item in self.cart_items:
            if item.get("restaurant_id"):
                self.last_restaurant_id = item["restaurant_id"]

            dish_id = item.get("dish_id")
            if dish_id:
                self.last_dish_id = dish_id


class WebTwiggyGenie:
    def __init__(self, client, session):
        self.client = client
        self.state = session

    

    async def call_tool(self, tool_name, arguments=None):
        result = await self.client.call_tool(
            tool_name,
            arguments or {},
        )
        return parse_result(result)

    async def get_menu(self, restaurant_id):
        data = await self.call_tool(
            "get_menu",
            {"restaurant_id": restaurant_id},
        )

        if data.get("success"):
            self.state.last_restaurant_id = restaurant_id
            self.state.remember_menu(data)

        return data

    async def get_cart(self):
        data = await self.call_tool("view_cart")

        if data.get("success"):
            self.state.remember_cart(data)

        return data

    async def checkout(self, events):
        data = await self.call_tool("preview_order")

        events.append({
            "type": "tool_call",
            "tool": "preview_order",
            "arguments": {},
        })
        events.append({
            "type": "tool_result",
            "tool": "preview_order",
            "result": data,
        })

        if not data.get("success"):
            events.append({
                "type": "message",
                "message": data.get(
                    "error",
                    data.get("message", "I couldn't generate the order preview.")
                ),
            })
            return

        confirmation_id = data.get("confirmation_id")

        if not confirmation_id:
            events.append({
                "type": "message",
                "message": "The backend did not return a valid confirmation ID. Please try again.",
            })
            return

        self.state.pending_preview = {
            "confirmation_id": confirmation_id,
            "total_amount": data.get("total_amount", 0),
            "requires_extra_confirmation": data.get(
                "requires_extra_confirmation", False
            ),
        }

        events.append({
            "type": "order_preview",
            "preview": data,
        })

        events.append({
            "type": "message",
            "message": "Please review your order. Type YES to continue or NO to cancel.",
        })

    async def handle_confirmation(self, message, delivery_address, events):
        preview = self.state.pending_preview

        if not preview:
            return

        if is_no(message):
            self.state.pending_preview = None
            self.state.pending_address = None
            events.append({
                "type": "message",
                "message": "Checkout cancelled. Your cart has not been ordered.",
            })
            return

        if not is_yes(message):
            events.append({
                "type": "message",
                "message": "Please type YES to continue or NO to cancel.",
            })
            return

        # First confirmation: ask for delivery address.
        if not self.state.pending_address:
            self.state.pending_address = {
                "confirmed": True,
            }

            events.append({
                "type": "message",
                "message": "Please enter your delivery address.",
            })
            events.append({
                "type": "input_required",
                "input": "delivery_address",
            })
            return

        # The address is collected by a separate web request.
        if not delivery_address or len(delivery_address.strip()) < 5:
            events.append({
                "type": "message",
                "message": "Please provide a valid delivery address (at least 5 characters).",
            })
            return

        if preview["requires_extra_confirmation"]:
            self.state.pending_address["address"] = delivery_address.strip()
            self.state.pending_address["awaiting_high_value_confirmation"] = True

            events.append({
                "type": "message",
                "message": (
                    f"This order totals ₹{preview['total_amount']}. "
                    "It exceeds ₹2,000. Please type YES again to confirm "
                    "the high-value order, or NO to cancel."
                ),
            })
            return

        await self.place_order(
            preview,
            delivery_address.strip(),
            False,
            events,
        )

    async def place_order(self, preview, address, high_value, events):
        self.state.pending_preview = None
        self.state.pending_address = None

        events.append({
            "type": "tool_call",
            "tool": "place_order",
            "arguments": {
                "confirmation_id": preview["confirmation_id"],
                "delivery_address": address,
                "confirm_high_value": high_value,
            },
        })

        try:
            data = await self.call_tool(
                "place_order",
                {
                    "confirmation_id": preview["confirmation_id"],
                    "delivery_address": address,
                    "confirm_high_value": high_value,
                },
            )

            events.append({
                "type": "tool_result",
                "tool": "place_order",
                "result": data,
            })

            if data.get("success"):
                events.append({
                    "type": "order_placed",
                    "order": data,
                })
                events.append({
                    "type": "message",
                    "message": f"Your order has been placed successfully. Order ID: {data.get('order_id')}.",
                })
            else:
                events.append({
                    "type": "message",
                    "message": data.get(
                        "error",
                        data.get("message", "The order could not be placed.")
                    ),
                })

        except Exception:
            events.append({
                "type": "message",
                "message": "The order could not be completed. Please check your cart and try again.",
            })

    async def process_message(self, message, delivery_address=None):
        events = []

        message = (message or "").strip()

        if not message:
            return [{
                "type": "message",
                "message": "Please enter a message.",
            }]

        # Pending high-value confirmation has priority.
        if self.state.pending_address and self.state.pending_address.get(
            "awaiting_high_value_confirmation"
        ):
            if is_no(message):
                self.state.pending_preview = None
                self.state.pending_address = None
                return [{
                    "type": "message",
                    "message": "High-value order confirmation declined. No order was placed.",
                }]

            if not is_yes(message):
                return [{
                    "type": "message",
                    "message": "Please type YES to confirm the high-value order or NO to cancel.",
                }]

            preview = self.state.pending_preview
            address = self.state.pending_address["address"]

            await self.place_order(
                preview,
                address,
                True,
                events,
            )
            return events

        # Pending checkout confirmation.
        if self.state.pending_preview:
            await self.handle_confirmation(
                message,
                delivery_address,
                events,
            )
            return events

        if is_yes(message) or is_no(message):
            return [{
                "type": "message",
                "message": "There is no pending confirmation.",
            }]

        try:
            intent = await asyncio.to_thread(
                understand_intent,
                message,
                self.state.context(),
            )
        except Exception:
            return [{
                "type": "message",
                "message": "I couldn't understand that request right now. Please try again.",
            }]

        action = intent.get("action", "clarify")

        self.state.remember("User", message)

        events.append({
            "type": "intent",
            "action": action,
        })

        try:
            if action == "search_restaurants":
                arguments = {
                    "search_query": intent.get("search_query", ""),
                    "cuisine": intent.get("cuisine", ""),
                    "max_price_band": 4,
                }

                events.append({
                    "type": "tool_call",
                    "tool": "search_restaurants",
                    "arguments": arguments,
                })

                data = await self.call_tool(
                    "search_restaurants",
                    arguments,
                )
                print("\n========== RESTAURANT SEARCH DEBUG ==========")
                print(json.dumps(data, indent=2, ensure_ascii=False))
                print("============================================\n")

                events.append({
                    "type": "tool_result",
                    "tool": "search_restaurants",
                    "result": data,
                })

                events.append({
                    "type": "message",
                    "message": (
                        "Here are the matching restaurants."
                        if data.get("success")
                        else data.get("error", "I couldn't find restaurants.")
                    ),
                })

            elif action == "get_menu":
                restaurant_id = (
                    intent.get("restaurant_id")
                    or self.state.last_restaurant_id
                )

                if not restaurant_id:
                    events.append({
                        "type": "message",
                        "message": "Which restaurant would you like to see the menu for?",
                    })
                    return events

                events.append({
                    "type": "tool_call",
                    "tool": "get_menu",
                    "arguments": {"restaurant_id": restaurant_id},
                })

                data = await self.get_menu(restaurant_id)

                events.append({
                    "type": "tool_result",
                    "tool": "get_menu",
                    "result": data,
                })

                if data.get("success"):
                    events.append({
                        "type": "menu_update",
                        "menu": data,
                    })
                else:
                    events.append({
                        "type": "message",
                        "message": data.get("error", "I couldn't retrieve that menu."),
                    })

            elif action in {"add_to_cart", "set_cart_quantity"}:
                dish_id = (
                    intent.get("dish_id")
                    or self.state.last_dish_id
                )
                quantity = intent.get("quantity", 1)

                if not dish_id or dish_id not in self.state.known_dish_ids:
                    events.append({
                        "type": "message",
                        "message": "Please retrieve the restaurant menu first and select a valid dish from it.",
                    })
                    return events

                if not isinstance(quantity, int) or not 1 <= quantity <= 20:
                    events.append({
                        "type": "message",
                        "message": "Quantity must be between 1 and 20.",
                    })
                    return events

                tool_name = action

                events.append({
                    "type": "tool_call",
                    "tool": tool_name,
                    "arguments": {
                        "dish_id": dish_id,
                        "quantity": quantity,
                    },
                })

                data = await self.call_tool(
                    tool_name,
                    {
                        "dish_id": dish_id,
                        "quantity": quantity,
                    },
                )

                events.append({
                    "type": "tool_result",
                    "tool": tool_name,
                    "result": data,
                })

                if data.get("success"):
                    self.state.last_dish_id = dish_id
                    self.state.remember_cart(data)

                    events.append({
                        "type": "cart_update",
                        "cart": data,
                    })
                else:
                    events.append({
                        "type": "message",
                        "message": data.get("error", "The cart could not be updated."),
                    })

            elif action == "view_cart":
                events.append({
                    "type": "tool_call",
                    "tool": "view_cart",
                    "arguments": {},
                })

                data = await self.get_cart()

                events.append({
                    "type": "tool_result",
                    "tool": "view_cart",
                    "result": data,
                })

                events.append({
                    "type": "cart_update",
                    "cart": data,
                })

            elif action in {"preview_order", "place_order"}:
                await self.checkout(events)

            elif action == "track_order":
                order_id = intent.get("order_id")

                if not order_id:
                    events.append({
                        "type": "message",
                        "message": "Please provide your order ID.",
                    })
                    return events

                arguments = {"order_id": int(order_id)}

                events.append({
                    "type": "tool_call",
                    "tool": "track_order",
                    "arguments": arguments,
                })

                data = await self.call_tool("track_order", arguments)

                events.append({
                    "type": "tool_result",
                    "tool": "track_order",
                    "result": data,
                })

            elif action == "cancel_order":
                order_id = intent.get("order_id")

                if not order_id:
                    events.append({
                        "type": "message",
                        "message": "Please provide your order ID.",
                    })
                    return events

                arguments = {"order_id": int(order_id)}

                events.append({
                    "type": "tool_call",
                    "tool": "cancel_order",
                    "arguments": arguments,
                })

                data = await self.call_tool("cancel_order", arguments)

                events.append({
                    "type": "tool_result",
                    "tool": "cancel_order",
                    "result": data,
                })

            elif action in {"clarify", "conversation"}:
                events.append({
                    "type": "message",
                    "message": intent.get(
                        "message",
                        "Could you clarify what you would like to order?",
                    ),
                })

            elif action == "replace_cart_item":
                events.append({
                    "type": "message",
                    "message": "Replacement requests are not yet enabled in the web interface. You can still manage your cart using the CLI.",
                })

            else:
                events.append({
                    "type": "message",
                    "message": "I couldn't understand that request. Please try again.",
                })

        except Exception:
            events.append({
                "type": "message",
                "message": "Something went wrong while processing your request. Please try again.",
            })

        self.state.remember("Genie", f"Action: {action}")

        return events
