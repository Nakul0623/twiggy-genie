
from sqlalchemy.orm import Session

from backend.app.models.commerce import Restaurant, Dish, User
from backend.app.services.eta import calculate_delivery_eta


def normalize(value: str) -> str:
    value = value.strip().lower().replace(" ", "_")

    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "tree_nuts": "tree_nut",
        "almonds": "almond",
        "cashews": "cashew"
    }

    return aliases.get(value, value)


def dish_matches_profile(dish: Dish, user: User) -> bool:
    if user.diet == "veg" and dish.veg_type != "veg":
        return False

    if user.diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            return False

    if user.diet == "eggetarian":
        if dish.veg_type not in ["veg", "egg"]:
            return False

    user_allergens = {
        normalize(item) for item in (user.allergens or [])
    }

    dish_allergens = {
        normalize(item) for item in (dish.allergens or [])
    }

    if user_allergens.intersection(dish_allergens):
        return False

    return True


def search_restaurants(
    db: Session,
    user: User,
    query: str | None = None,
    cuisine: str | None = None,
    min_rating: float = 0,
    open_only: bool = True,
    max_delivery_eta: int | None = None
):
    restaurants_query = db.query(Restaurant).filter(
        Restaurant.city.ilike(user.city)
    )

    if query:
        restaurants_query = restaurants_query.filter(
            Restaurant.name.ilike(f"%{query.strip()}%")
        )

    if cuisine:
        restaurants_query = restaurants_query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine.strip()}%")
        )

    if min_rating > 0:
        restaurants_query = restaurants_query.filter(
            Restaurant.rating >= min_rating
        )

    if open_only:
        restaurants_query = restaurants_query.filter(
            Restaurant.is_open.is_(True)
        )

    restaurants = restaurants_query.order_by(
        Restaurant.rating.desc()
    ).all()

    results = []

    for restaurant in restaurants:
        available_dishes = [
            dish for dish in restaurant.dishes
            if dish_matches_profile(dish, user)
        ]

        eta = None

        if available_dishes:
            # Conservative estimate: use the longest preparation time
            # among available dishes, assuming they are prepared together.
            prep_minutes = max(
                dish.prep_minutes for dish in available_dishes
            )

            eta = calculate_delivery_eta(
                restaurant=restaurant,
                prep_minutes=prep_minutes
            )

        if max_delivery_eta is not None:
            if eta is None or eta["delivery_eta_minutes"] > max_delivery_eta:
                continue

        results.append({
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "is_open": restaurant.is_open,
            "price_band": restaurant.price_band,
            "available_dishes_count": len(available_dishes),
            "delivery_eta": eta
        })

    return results


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    user: User
):
    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None or restaurant.city.lower() != user.city.lower():
        return None

    dishes = [
        dish for dish in restaurant.dishes
        if dish_matches_profile(dish, user)
    ]

    return {
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "city": restaurant.city,
        "is_open": restaurant.is_open,
        "dishes": [
            {
                "id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating
            }
            for dish in dishes
        ]
    }
