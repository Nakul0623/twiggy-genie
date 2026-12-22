import json
from pathlib import Path

path = Path("dataset/twiggy_genie_v1/dishes.json")

with open(path, encoding="utf-8") as f:
    dishes = json.load(f)

egg_dishes = [d for d in dishes if d["veg_type"].lower() == "egg"]

print("Total egg dishes:", len(egg_dishes))

for dish in egg_dishes[:10]:
    print(
        dish["id"],
        "| Restaurant:", dish["restaurant_id"],
        "| Name:", dish["name"],
        "| Allergens:", dish["allergens"]
    )