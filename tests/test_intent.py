import pytest

from agent.intent import deterministic_intent


@pytest.mark.parametrize(
    "message, expected",
    [
        (
            "Show my cart",
            {"action": "view_cart"},
        ),
        (
            "my cart",
            {"action": "view_cart"},
        ),
        (
            "Checkout",
            {"action": "preview_order"},
        ),
        (
            "Show menu R001",
            {
                "action": "get_menu",
                "restaurant_id": "R001",
            },
        ),
        (
            "Add D0009 to my cart",
            {
                "action": "add_to_cart",
                "dish_id": "D0009",
                "quantity": 1,
            },
        ),
        (
            "Add 2 more D0009 to my cart",
            {
                "action": "add_to_cart",
                "dish_id": "D0009",
                "quantity": 2,
            },
        ),
        (
            "Track order 123",
            {
                "action": "track_order",
                "order_id": 123,
            },
        ),
        (
            "Cancel order 123",
            {
                "action": "cancel_order",
                "order_id": 123,
            },
        ),
    ],
)
def test_deterministic_intents(message, expected):
    assert deterministic_intent(message) == expected


def test_complex_request_uses_fallback():
    assert (
        deterministic_intent(
            "Find vegetarian South Indian food"
        )
        is None
    )