
import json
from pathlib import Path

from backend.app.database import Base, engine, SessionLocal
from backend.app.models.commerce import Restaurant, Dish

DATA_DIR = Path("dataset/twiggy_genie_v1")


def import_data():
    restaurant_file = DATA_DIR / "restaurants.json"
    dish_file = DATA_DIR / "dishes.json"

    with open(restaurant_file, encoding="utf-8") as f:
        restaurants = json.load(f)

    with open(dish_file, encoding="utf-8") as f:
        dishes = json.load(f)

    Base.metadata.create_all(bind=engine)

    db = SessionLocal()

    try:
        # Import restaurants
        for item in restaurants:
            existing = db.get(Restaurant, item["id"])

            if existing:
                continue

            db.add(Restaurant(**item))

        db.flush()

        # Import dishes
        for item in dishes:
            existing = db.get(Dish, item["id"])

            if existing:
                continue

            db.add(Dish(**item))

        db.commit()

        restaurant_count = db.query(Restaurant).count()
        dish_count = db.query(Dish).count()

        print("\nDATA IMPORT SUCCESSFUL")
        print("----------------------")
        print("Restaurants:", restaurant_count)
        print("Dishes:", dish_count)

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    import_data()
