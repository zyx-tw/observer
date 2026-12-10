# Remove one person from people.json at once, by name or Keycloak id. The
# server reloads the file within 5 seconds; nothing else holds their vectors.
#
#   python3 scripts/forget.py --people /var/lib/observer/people.json <name or id>
import argparse
import json
import os


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--people", required=True)
    parser.add_argument("who")
    args = parser.parse_args()
    with open(args.people) as file:
        people = json.load(file)
    kept = [p for p in people["people"] if args.who not in (p["name"], p.get("id"))]
    removed = len(people["people"]) - len(kept)
    if not removed:
        raise SystemExit(f"{args.who}: not enrolled")
    people["people"] = kept
    tmp = args.people + ".tmp"
    with open(tmp, "w") as file:
        json.dump(people, file)
    os.replace(tmp, args.people)
    print(f"{args.who}: removed; {len(kept)} people left")


if __name__ == "__main__":
    main()
