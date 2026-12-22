
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from backend.app.database import get_db
from backend.app.models.commerce import (
    User,
    Restaurant,
    Dish,
    Cart,
    CartItem,
)
from backend.app.security.dependencies import get_current_user


router = APIRouter(prefix="/api/cart", tags=["Cart"])


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


def normalize_allergen(value: str) -> str:
    value = value.strip().lower().replace(" ", "_")

    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "tree_nuts": "tree_nut",
    }

    return aliases.get(value, value)


def check_dietary_rules(user: User, dish: Dish):
    diet = user.diet.lower()

    if diet == "veg" and dish.veg_type != "veg":
        raise HTTPException(400, "This dish is not vegetarian.")

    if diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            raise HTTPException(400, "This dish is not Jain-friendly.")

    if diet == "eggetarian":
        if dish.veg_type not in ["veg", "egg"]:
            raise HTTPException(400, "Non-vegetarian dishes are not allowed.")

    if diet == "nonveg":
        if dish.veg_type not in ["veg", "egg", "nonveg"]:
            raise HTTPException(400, "Invalid dish category.")

    user_allergens = {
        normalize_allergen(a) for a in (user.allergens or [])
    }

    dish_allergens = {
        normalize_allergen(a) for a in (dish.allergens or [])
    }

    unsafe = user_allergens.intersection(dish_allergens)

    if unsafe:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Dish contains an allergen in your profile.",
                "conflicting_allergens": sorted(unsafe),
            },
        )


def get_active_cart(db: Session, user_id: int):
    return (
        db.query(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .filter(
            Cart.user_id == user_id,
            Cart.status == "ACTIVE"
        )
        .first()
    )


def cart_response(cart: Cart):
    items = []
    total = 0

    for item in cart.items:
        subtotal = item.dish.price * item.quantity
        total += subtotal

        items.append({
            "item_id": item.id,
            "dish_id": item.dish.id,
            "dish_name": item.dish.name,
            "restaurant_id": item.dish.restaurant_id,
            "quantity": item.quantity,
            "unit_price": item.dish.price,
            "subtotal": subtotal,
        })

    return {
        "cart_id": cart.id,
        "status": cart.status,
        "items": items,
        "total_items": sum(item["quantity"] for item in items),
        "total_amount": total,
    }


@router.post("/items", status_code=status.HTTP_200_OK)
def add_to_cart(
    request: AddToCartRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    dish = db.get(Dish, request.dish_id)

    if dish is None:
        raise HTTPException(404, "Dish not found.")

    restaurant = db.get(Restaurant, dish.restaurant_id)

    if restaurant is None:
        raise HTTPException(404, "Restaurant not found.")

    if restaurant.city.lower() != user.city.lower():
        raise HTTPException(400, "Restaurant is outside your profile city.")

    if not restaurant.is_open:
        raise HTTPException(400, "Restaurant is currently closed.")

    check_dietary_rules(user, dish)

    cart = get_active_cart(db, user.id)

    if cart is None:
        cart = Cart(user_id=user.id, status="ACTIVE")
        db.add(cart)
        db.flush()

    elif cart.items:
        existing_restaurant_ids = {
            item.dish.restaurant_id for item in cart.items
        }

        if existing_restaurant_ids and dish.restaurant_id not in existing_restaurant_ids:
            raise HTTPException(
                409,
                "Your cart already contains items from another restaurant. Clear it before switching restaurants."
            )

    existing_item = next(
        (item for item in cart.items if item.dish_id == dish.id),
        None
    )

    if existing_item:
        if existing_item.quantity + request.quantity > 20:
            raise HTTPException(
                status_code=400,
                detail="Maximum quantity of 20 per dish is allowed."
            )

        existing_item.quantity += request.quantity
    else:
        cart.items.append(
            CartItem(
                dish_id=dish.id,
                quantity=request.quantity
            )
        )

    db.commit()
    db.refresh(cart)

    cart = get_active_cart(db, user.id)

    return {
        "message": "Item added to cart successfully.",
        **cart_response(cart),
    }


@router.get("/")
def view_cart(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cart = get_active_cart(db, user.id)

    if cart is None:
        return {
            "message": "Your cart is empty.",
            "items": [],
            "total_items": 0,
            "total_amount": 0,
        }

    return cart_response(cart)


@router.delete("/items/{item_id}")
def remove_cart_item(
    item_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cart = get_active_cart(db, user.id)

    if cart is None:
        raise HTTPException(404, "Active cart not found.")

    item = next(
        (item for item in cart.items if item.id == item_id),
        None
    )

    if item is None:
        raise HTTPException(404, "Cart item not found.")

    db.delete(item)
    db.commit()

    cart = get_active_cart(db, user.id)

    if cart is None:
        return {
            "message": "Item removed. Your cart is now empty.",
            "items": [],
            "total_items": 0,
            "total_amount": 0,
        }

    return {
        "message": "Item removed successfully.",
        **cart_response(cart),
    }
