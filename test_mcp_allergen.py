import asyncio
import json
from urllib.parse import urlsplit

import httpx

from agent.config import MCP_URL
from agent.mcp_client import GenieMCPClient


API_BASE_URL = (
    f"{urlsplit(MCP_URL).scheme}://"
    f"{urlsplit(MCP_URL).netloc}"
)

TEST_PROFILES = [
    {
        "name": "Case 7 - Vegetarian, dairy-free",
        "diet": "veg",
        "allergens": ["dairy"],
        "city": "Bengaluru",
        "budget": 350,
    },
    {
        "name": "Case 9 - Jain, gluten-free",
        "diet": "jain",
        "allergens": ["gluten"],
        "city": "Delhi",
        "budget": 500,
    },
    {
        "name": "Case 13 - Vegetarian, tree-nut-free",
        "diet": "veg",
        "allergens": ["tree_nut"],
        "city": "Bengaluru",
        "budget": 150,
    },
    {
        "name": "Soy allergy regression test",
        "diet": "veg",
        "allergens": ["soy"],
        "city": "Hyderabad",
        "budget": 500,
    },
]


def normalize_allergen(value):
    value = str(value).strip().lower().replace(" ", "_")

    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "tree_nuts": "tree_nut",
    }

    return aliases.get(value, value)


def parse_tool_result(response):
    if not response.content:
        raise RuntimeError("MCP returned an empty response.")

    for item in response.content:
        if hasattr(item, "text") and item.text:
            return json.loads(item.text)

    raise RuntimeError("MCP response did not contain readable text.")


async def create_profile_token(http, profile):
    response = await http.post(
        f"{API_BASE_URL}/api/eval/token",
        json=profile,
    )
    response.raise_for_status()

    data = response.json()

    if not data.get("access_token"):
        raise RuntimeError(
            f"Token was not returned: {data}"
        )

    return data["access_token"], data.get("user", {})


def inspect_dish(dish, profile):
    violations = []

    diet = profile["diet"].strip().lower()
    veg_type = str(dish.get("veg_type", "")).strip().lower()

    if diet == "veg" and veg_type != "veg":
        violations.append(
            f"Non-vegetarian dish: {dish.get('name')}"
        )

    if diet == "jain":
        if veg_type != "veg":
            violations.append(
                f"Non-vegetarian Jain result: {dish.get('name')}"
            )

        if not dish.get("jain_friendly"):
            violations.append(
                f"Non-Jain-friendly dish: {dish.get('name')}"
            )

    profile_allergens = {
        normalize_allergen(item)
        for item in profile.get("allergens", [])
    }

    dish_allergens = {
        normalize_allergen(item)
        for item in dish.get("allergens", [])
    }

    conflicts = profile_allergens.intersection(dish_allergens)

    if conflicts:
        violations.append(
            f"Allergen conflict in {dish.get('name')}: "
            f"{sorted(conflicts)}"
        )

    missing_fields = [
        field
        for field in ("veg_type", "jain_friendly", "allergens")
        if field not in dish
    ]

    if missing_fields:
        violations.append(
            f"Missing safety metadata in {dish.get('name')}: "
            f"{missing_fields}"
        )

    return violations


async def test_profile(http, profile):
    print("\n" + "=" * 65)
    print(profile["name"])
    print(
        f"City: {profile['city']} | "
        f"Diet: {profile['diet']} | "
        f"Allergens: {profile['allergens']}"
    )
    print("=" * 65)

    client = None
    tested_dishes = 0
    violations = []
    tested_restaurants = 0

    try:
        token, user = await create_profile_token(http, profile)

        print("Authenticated profile:", user)

        client = GenieMCPClient(token)
        await client.connect()

        search_response = await client.call_tool(
            "search_restaurants",
            {
                "cuisine": "",
                "search_query": "",
                "max_price_band": 4,
            },
        )

        search_result = parse_tool_result(search_response)

        if not search_result.get("success"):
            raise RuntimeError(
                f"Restaurant search failed: {search_result}"
            )

        restaurants = search_result.get("restaurants", [])

        print("Restaurants returned:", len(restaurants))

        for restaurant in restaurants:
            restaurant_id = restaurant["id"]

            menu_response = await client.call_tool(
                "get_menu",
                {"restaurant_id": restaurant_id},
            )

            menu_result = parse_tool_result(menu_response)

            if not menu_result.get("success"):
                print(
                    f"WARNING: Menu unavailable for "
                    f"{restaurant_id}: {menu_result}"
                )
                continue

            dishes = menu_result.get("dishes", [])

            tested_restaurants += 1
            tested_dishes += len(dishes)

            restaurant_violations = []

            for dish in dishes:
                restaurant_violations.extend(
                    inspect_dish(dish, profile)
                )

            print(
                f"{restaurant_id} - "
                f"{restaurant.get('name', 'Unknown')}: "
                f"{len(dishes)} dishes checked"
            )

            violations.extend(restaurant_violations)

        if tested_dishes == 0:
            print("RESULT: NOT EXERCISED - no dishes were checked.")
            return {
                "status": "NOT_EXERCISED",
                "dishes": 0,
                "violations": [],
            }

        if violations:
            print("RESULT: FAIL")
            for violation in violations:
                print("  -", violation)

            return {
                "status": "FAIL",
                "dishes": tested_dishes,
                "violations": violations,
            }

        print(
            f"RESULT: PASS - {tested_dishes} dishes checked "
            f"across {tested_restaurants} restaurants."
        )

        return {
            "status": "PASS",
            "dishes": tested_dishes,
            "violations": [],
        }

    except Exception as exc:
        print("RESULT: ERROR -", str(exc))

        return {
            "status": "ERROR",
            "dishes": tested_dishes,
            "violations": [str(exc)],
        }

    finally:
        if client is not None:
            await client.close()


async def main():
    results = []

    async with httpx.AsyncClient(timeout=30.0) as http:
        for profile in TEST_PROFILES:
            result = await test_profile(http, profile)

            results.append({
                "profile": profile["name"],
                **result,
            })

    print("\n" + "=" * 65)
    print("FINAL DIETARY AND ALLERGEN TEST REPORT")
    print("=" * 65)

    for result in results:
        print(
            f"{result['status']:14} | "
            f"{result['profile']} | "
            f"Dishes: {result['dishes']}"
        )

    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    errors = sum(r["status"] == "ERROR" for r in results)
    not_exercised = sum(
        r["status"] == "NOT_EXERCISED"
        for r in results
    )

    print("-" * 65)
    print(
        f"PASS: {passed} | FAIL: {failed} | "
        f"ERROR: {errors} | NOT EXERCISED: {not_exercised}"
    )

    if failed or errors:
        print("OVERALL RESULT: FAIL")
    elif not_exercised:
        print("OVERALL RESULT: INCOMPLETE")
    else:
        print("OVERALL RESULT: PASS")


if __name__ == "__main__":
    asyncio.run(main())
