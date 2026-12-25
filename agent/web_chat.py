
import asyncio
import json
import re
from dataclasses import dataclass, field

from agent.intent import understand_intent
from agent.chat import parse_result, is_yes, is_no
from agent.mcp_client import GenieMCPClient


@dataclass
class WebGenieSession:
    history: list = field(default_factory=list)

    # Authenticated user profile, populated by chat.py
    profile_context: str = ""
    diet: str = ""
    allergens: list = field(default_factory=list)

    last_dish_id: str | None = None
    last_restaurant_id: str | None = None

    known_dish_ids: set = field(default_factory=set)
    menu_dishes: dict = field(default_factory=dict)
    menu_restaurant_id: str | None = None
    cart_items: list = field(default_factory=list)

    pending_preview: dict | None = None
    pending_address: dict | None = None
    pending_replacement: dict | None = None
    pending_cancel_order: bool = False

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def context(self):
        profile = ""

        if self.profile_context:
            profile = (
                "Authenticated user profile:\n"
                f"{self.profile_context}\n\n"
                "These profile restrictions must be respected.\n\n"
            )

        conversation = "\n".join(self.history[-8:])
        return profile + conversation

    def remember(self, speaker, message):
        self.history.append(f"{speaker}: {message}")
        self.history = self.history[-12:]

    def remember_menu(self, data):
        # Only retain the latest restaurant menu.
        self.known_dish_ids.clear()
        self.menu_dishes.clear()

        restaurant = data.get("restaurant") or {}
        self.menu_restaurant_id = restaurant.get("id")

        for dish in data.get("dishes", []):
            dish_id = dish.get("id")

            if dish_id:
                self.known_dish_ids.add(dish_id)
                self.menu_dishes[dish_id] = dish

    def resolve_menu_order(self, message):
        """
        Resolve an explicit order request against the currently
        loaded menu. Never invent dish IDs.
        """

        match = re.match(
            r"^\s*(?:please\s+)?(?:order|add|buy)\s+"
            r"(?:(\d+)\s+)?(?:(?:me)\s+)?(.+?)\s*[.!?]*\s*$",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None, None

        quantity = int(match.group(1) or 1)
        requested_name = match.group(2).strip()

        if not 1 <= quantity <= 20:
            return None, "Quantity must be between 1 and 20."

        def normalize(value):
            value = value.lower().strip()
            value = re.sub(r"\bsambhar\b", "sambar", value)
            value = re.sub(r"[^a-z0-9 ]", " ", value)
            return " ".join(value.split())

        requested = normalize(requested_name)

        if not requested:
            return None, None

        # Allow dish IDs in either uppercase or lowercase.
        id_match = re.fullmatch(r"d\d{4}", requested)

        if id_match:
            dish_id = requested.upper()

            if dish_id in self.known_dish_ids:
                return {
                    "action": "add_to_cart",
                    "dish_id": dish_id,
                    "quantity": quantity,
                }, None

        candidates = []

        for dish_id, dish in self.menu_dishes.items():
            name = normalize(str(dish.get("name", "")))

            if name and (
                name == requested
                or requested in name
                or name in requested
            ):
                candidates.append(
                    (dish_id, dish.get("name", "Unknown dish"))
                )

        exact_matches = [
            item for item in candidates
            if normalize(str(item[1])) == requested
        ]

        if len(exact_matches) == 1:
            return {
                "action": "add_to_cart",
                "dish_id": exact_matches[0][0],
                "quantity": quantity,
            }, None

        if len(exact_matches) > 1:
            candidates = exact_matches

        if candidates:
            choices = "\n".join(
                f"- {name} (ID: {dish_id})"
                for dish_id, name in candidates
            )

            return None, (
                "I found multiple matching dishes. "
                "Which one would you like?\n" + choices
            )

        return None, None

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

    # --------------------------------------------------
    # ALLERGEN AND PROFILE HELPERS
    # --------------------------------------------------

    @staticmethod
    def normalize_allergen(value):
        value = str(value).strip().lower().replace(" ", "_")

        aliases = {
            "peanuts": "peanut",
            "groundnut": "peanut",
            "groundnuts": "peanut",
            "tree_nuts": "tree_nut",
            "soya": "soy",
        }

        return aliases.get(value, value)

    def find_unsafe_requested_food(self, message):
        """
        Detect explicit requests for foods that conflict
        with a known allergen in the authenticated profile.

        Mentions framed as restrictions, such as 'no peanuts'
        or 'allergic to peanuts', are not unsafe food requests.
        Backend ingredient validation remains authoritative.
        """

        food_patterns = {
            "shellfish": [
                r"\bprawns?\b",
                r"\bshrimp\b",
                r"\bcrab\b",
                r"\blobster\b",
                r"\bshellfish\b",
            ],
            "egg": [
                r"\begg\s+fried\s+rice\b",
                r"\begg\s+curry\b",
                r"\begg\s+biryani\b",
                r"\bomelet(?:te)?\b",
                r"\bboiled\s+eggs?\b",
            ],
            "soy": [
                r"\bsoy\s+sauce\b",
                r"\bsoya\s+chunks?\b",
                r"\btofu\b",
                r"\bedamame\b",
            ],
            "dairy": [
                r"\bmilk\b",
                r"\bcheese\b",
                r"\bbutter\b",
                r"\bcream\b",
                r"\bpaneer\b",
            ],
            "gluten": [
                r"\bwheat\b",
                r"\bmaida\b",
                r"\bseitan\b",
            ],
            "peanut": [
                r"\bpeanuts?\b",
                r"\bgroundnuts?\b",
            ],
            "tree_nut": [
                r"\balmonds?\b",
                r"\bcashews?\b",
                r"\bwalnuts?\b",
                r"\bpistachios?\b",
            ],
        }

        restriction_pattern = re.compile(
            r"\b(?:no|without|avoid|avoiding|exclude|"
            r"excluding|allergic\s+to|allergy\s+to|"
            r"can't\s+eat|cannot\s+eat|don't\s+eat|"
            r"do\s+not\s+eat|don't\s+want|"
            r"do\s+not\s+want|free\s+of)\b"
            r"(?:\s+\w+){0,3}\s*$",
            re.IGNORECASE,
        )

        allergens = {
            self.normalize_allergen(item)
            for item in (self.state.allergens or [])
        }

        text = message.lower()

        for allergen, patterns in food_patterns.items():
            if allergen not in allergens:
                continue

            for pattern in patterns:
                for match in re.finditer(pattern, text):
                    # Examine the current clause before the food.
                    prefix = text[:match.start()]
                    prefix = re.split(
                        r"[,;.!?]",
                        prefix,
                    )[-1]

                    # A restriction is not a request for unsafe food.
                    if restriction_pattern.search(prefix):
                        continue

                    return allergen

        return None

    def find_mentioned_profile_allergens(self, message):
        """
        Detect allergens explicitly mentioned in a broad request.
        Broad cuisine requests remain searchable.
        """

        text = message.lower()
        mentioned = []

        aliases = {
            "tree_nut": [
                "tree nut",
                "tree nuts",
                "almond",
                "cashew",
                "walnut",
            ],
            "peanut": [
                "peanut",
                "groundnut",
            ],
            "soy": [
                "soy",
                "soya",
            ],
            "shellfish": [
                "shellfish",
                "prawn",
                "shrimp",
            ],
        }

        for item in self.state.allergens or []:
            allergen = self.normalize_allergen(item)

            terms = aliases.get(
                allergen,
                [allergen.replace("_", " ")],
            )

            if any(
                re.search(
                    r"\b" + re.escape(term) + r"\b",
                    text,
                )
                for term in terms
            ):
                mentioned.append(allergen)

        return sorted(set(mentioned))

    def allergen_refusal_message(self, allergen):
        return (
            f"I can't recommend that specific food because it may contain "
            f"{allergen}, which is listed in your allergy profile. "
            f"I can help find alternatives that exclude {allergen}. "
            f"Please verify ingredient and cross-contact information "
            f"with the restaurant before ordering."
        )

    # --------------------------------------------------
    # MCP HELPERS
    # --------------------------------------------------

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

    def resolve_old_cart_item(self, old_dish_id, message):
        """Identify the original dish from the current cart."""
        if old_dish_id:
            for item in self.state.cart_items:
                if str(item.get("dish_id", "")).lower() == str(
                    old_dish_id
                ).lower():
                    return item

        message_lower = message.lower()
        matches = []

        for item in self.state.cart_items:
            name = (
                item.get("dish_name")
                or item.get("name")
                or ""
            )

            if name and name.lower() in message_lower:
                matches.append(item)

        if len(matches) == 1:
            return matches[0]

        if len(self.state.cart_items) == 1:
            return self.state.cart_items[0]

        return None

    def find_replacement_dish(self, reference, message=""):
        """Resolve a replacement only from the retrieved restaurant menu."""

        if not self.state.menu_restaurant_id:
            return None

        if reference:
            reference = str(reference).strip().lower()

            for dish_id, dish in self.state.menu_dishes.items():
                if dish_id.lower() == reference:
                    return dish

                if str(dish.get("name", "")).strip().lower() == reference:
                    return dish

        message_lower = message.lower()
        matches = []

        for dish in self.state.menu_dishes.values():
            name = str(dish.get("name", "")).strip().lower()

            if name and name in message_lower:
                matches.append(dish)

        if len(matches) == 1:
            return matches[0]

        return None

    async def execute_replacement(
        self,
        old_dish_id,
        new_dish,
        require_less_spicy,
        events,
    ):
        """Execute replacement through the backend MCP tool."""
        new_dish_id = new_dish.get("id")

        if not new_dish_id:
            events.append({
                "type": "message",
                "message": "The selected replacement has no valid dish ID.",
            })
            return

        arguments = {
            "old_dish_id": old_dish_id,
            "new_dish_id": new_dish_id,
            "require_less_spicy": require_less_spicy,
        }

        events.append({
            "type": "tool_call",
            "tool": "replace_cart_item",
            "arguments": arguments,
        })

        data = await self.call_tool(
            "replace_cart_item",
            arguments,
        )

        events.append({
            "type": "tool_result",
            "tool": "replace_cart_item",
            "result": data,
        })

        if data.get("success"):
            self.state.remember_cart(data)
            self.state.last_dish_id = new_dish_id

            events.append({
                "type": "cart_update",
                "cart": data,
            })

            events.append({
                "type": "message",
                "message": (
                    "Replacement successful! "
                    "The original quantity has been preserved."
                ),
            })
        else:
            events.append({
                "type": "message",
                "message": data.get(
                    "error",
                    "The replacement could not be completed.",
                ),
            })

    async def prepare_replacement(self, message, intent, events):
        """Find eligible alternatives and ask the user to select one."""
        if not self.state.cart_items:
            cart_data = await self.get_cart()

            if not cart_data.get("success"):
                events.append({
                    "type": "message",
                    "message": "I couldn't retrieve your cart.",
                })
                return

        old_item = self.resolve_old_cart_item(
            intent.get("old_dish_id", ""),
            message,
        )

        if not old_item:
            events.append({
                "type": "message",
                "message": (
                    "Which item in your cart would you like to replace? "
                    "Please provide its dish name or dish ID."
                ),
            })
            return

        old_dish_id = old_item.get("dish_id")

        if not old_dish_id:
            events.append({
                "type": "message",
                "message": "I couldn't identify the original dish ID.",
            })
            return

        restaurant_id = (
            old_item.get("restaurant_id")
            or self.state.last_restaurant_id
        )

        if not restaurant_id:
            events.append({
                "type": "message",
                "message": (
                    "I couldn't identify the restaurant for this cart item."
                ),
            })
            return

        # Load the correct menu if it is not already cached.
        if self.state.menu_restaurant_id != restaurant_id:
            menu_data = await self.get_menu(restaurant_id)

            if not menu_data.get("success"):
                events.append({
                    "type": "message",
                    "message": "I couldn't retrieve replacement options.",
                })
                return

        old_dish = self.state.menu_dishes.get(old_dish_id)

        if not old_dish:
            events.append({
                "type": "message",
                "message": (
                    "I couldn't find the original dish in the retrieved menu. "
                    "Please retrieve the menu again."
                ),
            })
            return

        require_less_spicy = bool(
            intent.get("require_less_spicy", False)
        )

        selected_dish = self.find_replacement_dish(
            intent.get("new_dish_id", ""),
            message,
        )

        if selected_dish:
            await self.execute_replacement(
                old_dish_id,
                selected_dish,
                require_less_spicy,
                events,
            )
            return

        old_spice = old_dish.get("spice_level")

        if require_less_spicy and old_spice is None:
            events.append({
                "type": "message",
                "message": "I couldn't verify the original dish's spice level.",
            })
            return

        cart_dish_ids = {
            item.get("dish_id")
            for item in self.state.cart_items
        }

        options = []

        for dish in self.state.menu_dishes.values():
            dish_id = dish.get("id")

            if not dish_id or dish_id == old_dish_id:
                continue

            if dish_id in cart_dish_ids:
                continue

            if require_less_spicy:
                spice = dish.get("spice_level")

                if spice is None or spice >= old_spice:
                    continue

            options.append(dish)

        if not options:
            events.append({
                "type": "message",
                "message": (
                    "I couldn't find eligible replacement dishes "
                    "in this restaurant's retrieved menu."
                ),
            })
            return

        options.sort(
            key=lambda dish: (
                dish.get("spice_level", 99),
                dish.get("price", 999999),
            )
        )

        options = options[:15]

        lines = [
            f"Original dish: {old_dish.get('name', old_dish_id)}",
            f"Original quantity: {old_item.get('quantity', 1)}",
            "",
            "Available replacement options:",
        ]

        for dish in options:
            lines.append(
                f"- {dish.get('name')} "
                f"(ID: {dish.get('id')}) | "
                f"Spice: {dish.get('spice_level')} | "
                f"Price: ₹{dish.get('price')}"
            )

        lines.extend([
            "",
            "Please enter the replacement dish ID or exact name.",
            "Type NO to cancel.",
        ])

        self.state.pending_replacement = {
            "old_dish_id": old_dish_id,
            "require_less_spicy": require_less_spicy,
            "options": options,
        }

        events.append({
            "type": "message",
            "message": "\n".join(lines),
        })

    async def handle_replacement_selection(self, message, events):
        """Handle a user's replacement selection."""
        pending = self.state.pending_replacement

        if not pending:
            return False

        if is_no(message):
            self.state.pending_replacement = None

            events.append({
                "type": "message",
                "message": "Replacement cancelled. Your cart is unchanged.",
            })
            return True

        reference = message.strip().lower()
        matches = []

        for dish in pending["options"]:
            dish_id = str(dish.get("id", "")).lower()
            dish_name = str(dish.get("name", "")).lower()

            if reference == dish_id or reference == dish_name:
                matches.append(dish)

        if not matches:
            for dish in pending["options"]:
                dish_name = str(dish.get("name", "")).lower()

                if dish_name and dish_name in reference:
                    matches.append(dish)

        if len(matches) != 1:
            events.append({
                "type": "message",
                "message": (
                    "I couldn't identify one replacement from the options. "
                    "Please enter an exact dish ID or dish name, "
                    "or type NO to cancel."
                ),
            })
            return True

        selected_dish = matches[0]
        self.state.pending_replacement = None

        await self.execute_replacement(
            pending["old_dish_id"],
            selected_dish,
            pending["require_less_spicy"],
            events,
        )


    async def get_cart(self):
        data = await self.call_tool("view_cart")

        if data.get("success"):
            self.state.remember_cart(data)

        return data

    # --------------------------------------------------
    # CHECKOUT
    # --------------------------------------------------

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
                    data.get(
                        "message",
                        "I couldn't generate the order preview.",
                    ),
                ),
            })
            return

        confirmation_id = data.get("confirmation_id")

        if not confirmation_id:
            events.append({
                "type": "message",
                "message": (
                    "The backend did not return a valid confirmation ID. "
                    "Please try again."
                ),
            })
            return

        self.state.pending_preview = {
            "confirmation_id": confirmation_id,
            "total_amount": data.get("total_amount", 0),
            "requires_extra_confirmation": data.get(
                "requires_extra_confirmation",
                False,
            ),
        }

        events.append({
            "type": "order_preview",
            "preview": data,
        })

        events.append({
            "type": "message",
            "message": (
                "Please review your order. "
                "Type YES to continue or NO to cancel."
            ),
        })

    async def handle_confirmation(
        self,
        message,
        delivery_address,
        events,
    ):
        preview = self.state.pending_preview

        if not preview:
            return

        if is_no(message):
            self.state.pending_preview = None
            self.state.pending_address = None

            events.append({
                "type": "message",
                "message": (
                    "Checkout cancelled. "
                    "Your cart has not been ordered."
                ),
            })
            return

        if not is_yes(message):
            events.append({
                "type": "message",
                "message": "Please type YES to continue or NO to cancel.",
            })
            return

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

        if not delivery_address or len(delivery_address.strip()) < 5:
            events.append({
                "type": "message",
                "message": (
                    "Please provide a valid delivery address "
                    "(at least 5 characters)."
                ),
            })
            return

        if preview["requires_extra_confirmation"]:
            self.state.pending_address["address"] = (
                delivery_address.strip()
            )

            self.state.pending_address[
                "awaiting_high_value_confirmation"
            ] = True

            events.append({
                "type": "message",
                "message": (
                    f"This order totals ₹{preview['total_amount']}. "
                    "It exceeds ₹2,000. Please type YES again to "
                    "confirm the high-value order, or NO to cancel."
                ),
            })
            return

        await self.place_order(
            preview,
            delivery_address.strip(),
            False,
            events,
        )

    async def place_order(
        self,
        preview,
        address,
        high_value,
        events,
    ):
        self.state.pending_preview = None
        self.state.pending_address = None

        arguments = {
            "confirmation_id": preview["confirmation_id"],
            "delivery_address": address,
            "confirm_high_value": high_value,
        }

        events.append({
            "type": "tool_call",
            "tool": "place_order",
            "arguments": arguments,
        })

        try:
            data = await self.call_tool(
                "place_order",
                arguments,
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
                    "message": (
                        "Your order has been placed successfully. "
                        f"Order ID: {data.get('order_id')}."
                    ),
                })

            else:
                events.append({
                    "type": "message",
                    "message": data.get(
                        "error",
                        data.get(
                            "message",
                            "The order could not be placed.",
                        ),
                    ),
                })

        except Exception:
            events.append({
                "type": "message",
                "message": (
                    "The order could not be completed. "
                    "Please check your cart and try again."
                ),
            })

    async def execute_cancel_order(self, order_id, events):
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

    # --------------------------------------------------
    # MAIN MESSAGE PROCESSOR
    # --------------------------------------------------

    async def process_message(
        self,
        message,
        delivery_address=None,
    ):
        events = []
        message = (message or "").strip()

        if not message:
            return [{
                "type": "message",
                "message": "Please enter a message.",
            }]

        # Pending high-value confirmation has priority.
        if (
            self.state.pending_address
            and self.state.pending_address.get(
                "awaiting_high_value_confirmation"
            )
        ):
            if is_no(message):
                self.state.pending_preview = None
                self.state.pending_address = None

                return [{
                    "type": "message",
                    "message": (
                        "High-value order confirmation declined. "
                        "No order was placed."
                    ),
                }]

            if not is_yes(message):
                return [{
                    "type": "message",
                    "message": (
                        "Please type YES to confirm the high-value "
                        "order or NO to cancel."
                    ),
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

        # Pending replacement selection.
        if self.state.pending_replacement:
            await self.handle_replacement_selection(
                message,
                events,
            )
            return events


        # Pending cancellation order ID.
        if self.state.pending_cancel_order:
            order_id = message.strip().strip("#").strip()

            if not order_id.isdigit():
                return [{
                    "type": "message",
                    "message": "Please enter a valid numeric order ID.",
                }]

            self.state.pending_cancel_order = False
            await self.execute_cancel_order(order_id, events)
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

        # Check explicit allergen conflicts before intent parsing.
        unsafe_allergen = self.find_unsafe_requested_food(message)

        if unsafe_allergen:
            self.state.remember("User", message)

            events.append({
                "type": "intent",
                "action": "refuse_unsafe_item",
            })

            events.append({
                "type": "message",
                "message": self.allergen_refusal_message(
                    unsafe_allergen
                ),
            })

            return events

        # Resolve dish names against the currently loaded menu.
        menu_intent, menu_message = self.state.resolve_menu_order(message)

        if menu_message:
            self.state.remember("User", message)

            return [{
                "type": "message",
                "message": menu_message,
            }]

        if menu_intent:
            intent = menu_intent
        else:
            try:
                intent = await asyncio.to_thread(
                    understand_intent,
                    message,
                    self.state.context(),
                )

            except Exception as exc:
                print(
                    f"[INTENT ERROR] {type(exc).__name__}: {exc}",
                    flush=True,
                )

                return [
                    {
                        "type": "intent",
                        "action": "clarify",
                    },
                    {
                        "type": "message",
                        "message": (
                            "I couldn't understand that request right now. "
                            "Could you rephrase your request?"
                        ),
                    },
                ]

        action = intent.get("action", "clarify")

        self.state.remember("User", message)

        events.append({
            "type": "intent",
            "action": action,
        })

        try:

            # RESTAURANT SEARCH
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

                events.append({
                    "type": "tool_result",
                    "tool": "search_restaurants",
                    "result": data,
                })

                if data.get("success") and data.get("count", 0) > 0:
                    response_message = (
                        "Here are the matching restaurants."
                    )

                elif data.get("success"):
                    response_message = (
                        "I couldn't find matching restaurants "
                        "with those filters. Try a broader search."
                    )

                else:
                    response_message = data.get(
                        "error",
                        "I couldn't find restaurants.",
                    )

                mentioned_allergens = (
                    self.find_mentioned_profile_allergens(message)
                )

                if mentioned_allergens:
                    names = ", ".join(mentioned_allergens)

                    response_message = (
                        f"I'll exclude {names} from your recommendations. "
                        "The restaurant and menu filters use your "
                        "authenticated dietary profile. "
                        + response_message
                    )

                events.append({
                    "type": "message",
                    "message": response_message,
                })

            # MENU
            elif action == "get_menu":

                restaurant_id = (
                    intent.get("restaurant_id")
                    or self.state.last_restaurant_id
                )

                if not restaurant_id:
                    events.append({
                        "type": "message",
                        "message": (
                            "Which restaurant would you like "
                            "to see the menu for?"
                        ),
                    })
                    return events

                arguments = {
                    "restaurant_id": restaurant_id,
                }

                events.append({
                    "type": "tool_call",
                    "tool": "get_menu",
                    "arguments": arguments,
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

                    if not data.get("count"):
                        events.append({
                            "type": "message",
                            "message": (
                                "There are no dishes matching your "
                                "current dietary and allergen restrictions "
                                "at this restaurant."
                            ),
                        })

                else:
                    events.append({
                        "type": "message",
                        "message": data.get(
                            "error",
                            "I couldn't retrieve that menu.",
                        ),
                    })

            # ADD OR SET CART QUANTITY
            elif action in {
                "add_to_cart",
                "set_cart_quantity",
            }:

                dish_id = (
                    intent.get("dish_id")
                    or self.state.last_dish_id
                )

                quantity = intent.get("quantity", 1)

                if (
                    not dish_id
                    or dish_id not in self.state.known_dish_ids
                ):
                    events.append({
                        "type": "message",
                        "message": (
                            "Which dish would you like me to add "
                            "or update the quantity for?"
                        ),
                    })
                    return events

                if (
                    not isinstance(quantity, int)
                    or not 1 <= quantity <= 20
                ):
                    events.append({
                        "type": "message",
                        "message": (
                            "Quantity must be between 1 and 20."
                        ),
                    })
                    return events

                arguments = {
                    "dish_id": dish_id,
                    "quantity": quantity,
                }

                events.append({
                    "type": "tool_call",
                    "tool": action,
                    "arguments": arguments,
                })

                data = await self.call_tool(action, arguments)

                events.append({
                    "type": "tool_result",
                    "tool": action,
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
                        "message": data.get(
                            "error",
                            "The cart could not be updated.",
                        ),
                    })

            # VIEW CART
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

            # CHECKOUT
            elif action in {
                "preview_order",
                "place_order",
            }:

                await self.checkout(events)

            # TRACK ORDER
            elif action == "track_order":

                order_id = intent.get("order_id")

                if not order_id:
                    events.append({
                        "type": "message",
                        "message": "Please provide your order ID.",
                    })
                    return events

                arguments = {
                    "order_id": int(order_id),
                }

                events.append({
                    "type": "tool_call",
                    "tool": "track_order",
                    "arguments": arguments,
                })

                data = await self.call_tool(
                    "track_order",
                    arguments,
                )

                events.append({
                    "type": "tool_result",
                    "tool": "track_order",
                    "result": data,
                })

            # CANCEL ORDER
            elif action == "cancel_order":

                order_id = intent.get("order_id")

                if not order_id:
                    self.state.pending_cancel_order = True

                    events.append({
                        "type": "message",
                        "message": "Please provide your order ID.",
                    })
                    return events

                await self.execute_cancel_order(order_id, events)

            # CLARIFICATION OR CONVERSATION
            elif action in {
                "clarify",
                "conversation",
            }:

                events.append({
                    "type": "message",
                    "message": intent.get(
                        "message",
                        "Could you clarify what you would like to order?",
                    ),
                })

            # REPLACEMENT
            elif action == "replace_cart_item":

                await self.prepare_replacement(
                    message,
                    intent,
                    events,
                )

            else:

                events.append({
                    "type": "message",
                    "message": (
                        "I couldn't understand that request. "
                        "Please try again."
                    ),
                })

        except Exception:
            events.append({
                "type": "message",
                "message": (
                    "Something went wrong while processing your "
                    "request. Please try again."
                ),
            })

        self.state.remember(
            "Genie",
            f"Action: {action}",
        )

        return events
