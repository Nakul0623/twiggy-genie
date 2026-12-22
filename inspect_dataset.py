
import json
import csv
from pathlib import Path

DATA_DIR = Path("dataset/twiggy_genie_v1")

def inspect_csv(filename):
    path = DATA_DIR / filename
    print(f"\n{'=' * 60}")
    print(f"CSV FILE: {filename}")
    print("=" * 60)

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print("Total records:", len(rows))
    print("Columns:", reader.fieldnames)

    if rows:
        print("\nFirst record:")
        print(json.dumps(rows[0], indent=2, ensure_ascii=False))

def inspect_json(filename):
    path = DATA_DIR / filename
    print(f"\n{'=' * 60}")
    print(f"JSON FILE: {filename}")
    print("=" * 60)

    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)

    print("Data type:", type(data).__name__)

    if isinstance(data, list):
        print("Total records:", len(data))
        if data:
            print("\nFirst record:")
            print(json.dumps(data[0], indent=2, ensure_ascii=False))

    elif isinstance(data, dict):
        print("Top-level keys:", list(data.keys()))
        print("\nSample data:")
        print(json.dumps(data, indent=2, ensure_ascii=False)[:4000])

def inspect_readme():
    path = DATA_DIR / "README.md"
    print("\n" + "=" * 60)
    print("DATASET README")
    print("=" * 60)
    print(path.read_text(encoding="utf-8"))

if __name__ == "__main__":
    inspect_readme()
    inspect_csv("restaurants.csv")
    inspect_csv("dishes.csv")
    inspect_json("restaurants.json")
    inspect_json("dishes.json")
    inspect_json("intents.json")
