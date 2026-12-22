
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload

from backend.app.database import get_db
from backend.app.models.commerce import (
    User,
    Cart,
    CartItem,
    Restaurant,
    Order,
    OrderItem,
    Confirmation,
)
from backend.app.security.dependencies import get_current_user
from backend.app.services.eta import calculate_delivery_eta


router = APIRouter(prefix="/api/orders", tags=["Orders"])

CONFIRMATION_MINUTES = 5
HIGH_VALUE_LIMIT = 2000

# Order simulator timings in seconds.
# These timings are measured from the order creation time.
ORDER_STATUS_TIMINGS = {
    "PLACED": 0,
    "ACCEPTED": 15,
    "PREPARING": 30,
    "OUT_FOR_DELIVERY": 60,
    "DELIVERED": 90,
}


# ==================================================
# REQUEST SCHEMAS
# ==================================================

class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    delivery_address: str | None = Field(
        default=None,
        min_length=5
    )
    confirm_high_value: bool = False


# ==================================================
# CART HELPERS
# ==================================================

def get_active_cart(db: Session, user_id: int):
    return (
        db.query(Cart)
        .options(
            joinedload(Cart.items).joinedload(CartItem.dish)
        )
        .filter(
            Cart.user_id == user_id,
            Cart.status == "ACTIVE"
        )
        .first()
    )


def calculate_total(cart: Cart) -> int:
    return sum(
        item.dish.price * item.quantity
        for item in cart.items
    )


def create_cart_fingerprint(cart: Cart) -> str:
    cart_data = {
        "cart_id": cart.id,
        "items": sorted(
            [
                {
                    "dish_id": item.dish_id,
                    "quantity": item.quantity,
                    "price": item.dish.price,
                }
                for item in cart.items
            ],
            key=lambda item: item["dish_id"]
        )
    }

    raw = repr(cart_data).encode("utf-8")

    return hashlib.sha256(raw).hexdigest()


# ==================================================
# RESTAURANT VALIDATION
# ==================================================

def check_restaurant(cart: Cart, user: User, db: Session):
    if not cart.items:
        raise HTTPException(400, "Your cart is empty.")

    restaurant_ids = {
        item.dish.restaurant_id
        for item in cart.items
    }

    if len(restaurant_ids) != 1:
        raise HTTPException(
            400,
            "Your cart must contain items from only one restaurant."
        )

    restaurant_id = next(iter(restaurant_ids))

    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None:
        raise HTTPException(404, "Restaurant not found.")

    if restaurant.city.lower() != user.city.lower():
        raise HTTPException(
            400,
            "Restaurant is outside your profile city."
        )

    if not restaurant.is_open:
        raise HTTPException(
            400,
            "Restaurant is currently closed."
        )

    return restaurant


# ==================================================
# CONFIRMATION HELPERS
# ==================================================

def is_expired(expires_at: datetime) -> bool:
    # SQLite may return a naive datetime.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(
            tzinfo=timezone.utc
        )

    return expires_at <= datetime.now(timezone.utc)


# ==================================================
# ORDER LIFECYCLE SIMULATOR
# ==================================================

def advance_order_status(order: Order) -> str:
    """
    Advance an order through its lifecycle based on elapsed time.

    PLACED            : 0-14 seconds
    ACCEPTED          : 15-29 seconds
    PREPARING         : 30-59 seconds
    OUT_FOR_DELIVERY  : 60-89 seconds
    DELIVERED         : 90+ seconds

    CANCELLED orders never advance.
    """

    if order.status in ("CANCELLED", "DELIVERED"):
        return order.status

    created_at = order.created_at

    if created_at is None:
        return order.status

    # Handle SQLite naive datetime values.
    if created_at.tzinfo is None:
        created_at = created_at.replace(
            tzinfo=timezone.utc
        )

    elapsed_seconds = max(
        0,
        (
            datetime.now(timezone.utc) - created_at
        ).total_seconds()
    )

    if elapsed_seconds >= ORDER_STATUS_TIMINGS["DELIVERED"]:
        new_status = "DELIVERED"

    elif elapsed_seconds >= ORDER_STATUS_TIMINGS["OUT_FOR_DELIVERY"]:
        new_status = "OUT_FOR_DELIVERY"

    elif elapsed_seconds >= ORDER_STATUS_TIMINGS["PREPARING"]:
        new_status = "PREPARING"

    elif elapsed_seconds >= ORDER_STATUS_TIMINGS["ACCEPTED"]:
        new_status = "ACCEPTED"

    else:
        new_status = "PLACED"

    if order.status != new_status:
        order.status = new_status

    return order.status


# ==================================================
# DELIVERY ETA
# ==================================================

def calculate_cart_eta(cart: Cart, restaurant: Restaurant):
    """
    Estimate preparation and delivery time.

    Items from the same restaurant are assumed to be
    prepared concurrently, so the longest preparation
    time is used.
    """

    prep_minutes = max(
        item.dish.prep_minutes
        for item in cart.items
    )

    return calculate_delivery_eta(
        restaurant=restaurant,
        prep_minutes=prep_minutes,
    )


# ==================================================
# PREVIEW ORDER
# ==================================================

@router.post("/preview")
def preview_order(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cart = get_active_cart(db, user.id)

    if cart is None or not cart.items:
        raise HTTPException(
            400,
            "Your cart is empty."
        )

    restaurant = check_restaurant(cart, user, db)

    total = calculate_total(cart)

    eta = calculate_cart_eta(
        cart,
        restaurant
    )

    confirmation_id = secrets.token_urlsafe(32)

    fingerprint = create_cart_fingerprint(cart)

    confirmation = Confirmation(
        confirmation_id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_fingerprint=fingerprint,
        expires_at=datetime.now(timezone.utc)
        + timedelta(minutes=CONFIRMATION_MINUTES),
        used=False,
    )

    db.add(confirmation)
    db.commit()

    return {
        "success": True,
        "message": "Order preview generated successfully.",
        "cart_id": cart.id,
        "restaurant": restaurant.name,
        "items": [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price": item.dish.price,
                "subtotal": (
                    item.dish.price * item.quantity
                ),
            }
            for item in cart.items
        ],
        "total_amount": total,
        "profile_budget": user.default_budget,
        "over_profile_budget": (
            total > user.default_budget
        ),
        "requires_extra_confirmation": (
            total > HIGH_VALUE_LIMIT
        ),
        "delivery_eta": eta,
        "confirmation_id": confirmation_id,
        "expires_in_minutes": CONFIRMATION_MINUTES,
    }


# ==================================================
# PLACE ORDER
# ==================================================

@router.post("/place")
def place_order(
    request: PlaceOrderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    confirmation = (
        db.query(Confirmation)
        .filter(
            Confirmation.confirmation_id
            == request.confirmation_id,
            Confirmation.user_id == user.id,
        )
        .with_for_update()
        .first()
    )

    if confirmation is None:
        raise HTTPException(
            400,
            "Invalid confirmation ID."
        )

    if confirmation.used:
        raise HTTPException(
            400,
            "This confirmation ID has already been used."
        )

    if is_expired(confirmation.expires_at):
        raise HTTPException(
            400,
            "Confirmation ID has expired. Preview your order again."
        )

    cart = get_active_cart(db, user.id)

    if cart is None or not cart.items:
        raise HTTPException(
            400,
            "Your cart is empty."
        )

    if cart.id != confirmation.cart_id:
        raise HTTPException(
            400,
            "Your cart has changed. Preview your order again."
        )

    current_fingerprint = create_cart_fingerprint(cart)

    if current_fingerprint != confirmation.cart_fingerprint:
        raise HTTPException(
            400,
            "Your cart contents or prices have changed. Preview again."
        )

    restaurant = check_restaurant(
        cart,
        user,
        db
    )

    # Revalidate dietary and allergen restrictions at order time.
    from backend.app.routers.cart import check_dietary_rules

    for item in cart.items:
        check_dietary_rules(user, item.dish)

    total = calculate_total(cart)

    if total > HIGH_VALUE_LIMIT and not request.confirm_high_value:
        raise HTTPException(
            400,
            "This order exceeds Rs. 2,000. "
            "Explicitly confirm the high-value order."
        )

    delivery_address = (
        request.delivery_address or user.address
    )

    if (
        not delivery_address
        or len(delivery_address.strip()) < 5
    ):
        raise HTTPException(
            400,
            "Please provide a valid delivery address."
        )

    try:
        # Atomically consume the confirmation to prevent replay.
        result = db.execute(
            update(Confirmation)
            .where(
                Confirmation.id == confirmation.id,
                Confirmation.used.is_(False),
            )
            .values(used=True)
        )

        if result.rowcount != 1:
            db.rollback()

            raise HTTPException(
                400,
                "Confirmation already used. Preview again."
            )

        order = Order(
            user_id=user.id,
            status="PLACED",
            total_amount=total,
            delivery_address=delivery_address.strip(),
            restaurant_id=restaurant.id,
        )

        db.add(order)
        db.flush()

        for item in cart.items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=item.dish_id,
                    dish_name=item.dish.name,
                    unit_price=item.dish.price,
                    quantity=item.quantity,
                )
            )

        cart.status = "COMPLETED"

        db.commit()
        db.refresh(order)

        return {
            "success": True,
            "message": "Order placed successfully.",
            "order_id": order.id,
            "status": order.status,
            "restaurant": restaurant.name,
            "total_amount": order.total_amount,
            "delivery_address": order.delivery_address,
            "confirmation_used": True,
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


# ==================================================
# TRACK ORDER
# ==================================================

@router.get("/{order_id}/track")
def track_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    order = (
        db.query(Order)
        .options(joinedload(Order.items))
        .filter(
            Order.id == order_id,
            Order.user_id == current_user.id
        )
        .first()
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    # Run the lifecycle simulator whenever the order is tracked.
    previous_status = order.status

    current_status = advance_order_status(order)

    if current_status != previous_status:
        db.commit()
        db.refresh(order)

    return {
        "success": True,
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "restaurant_id": order.restaurant_id,
        "created_at": order.created_at.isoformat(),
        "delivery_address": order.delivery_address,
        "items": [
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price
            }
            for item in order.items
        ]
    }


# ==================================================
# CANCEL ORDER
# ==================================================

@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order.status == "CANCELLED":
        raise HTTPException(
            status_code=400,
            detail="Order is already cancelled"
        )

    if order.status == "DELIVERED":
        raise HTTPException(
            status_code=400,
            detail="Delivered orders cannot be cancelled"
        )

    order.status = "CANCELLED"

    db.commit()
    db.refresh(order)

    return {
        "success": True,
        "message": "Order cancelled successfully",
        "order_id": order.id,
        "status": order.status
    }
