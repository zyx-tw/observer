# Enrol one person from their labelled faces in gallery.winlab.tw. gallery
# already holds an ArcFace w600k_r50 vector per face (the recogniser observer
# runs), so no photo is copied: this reads the vectors that
# scripts/gallery-faces.sql exports, keeps the faces that agree with the rest,
# and writes or updates the person in people.json (vectors and the chosen file
# list only).
#
#   python3 scripts/enrol.py --name 詹詠翔 --id <keycloak id> --faces export.json --people people.json [--min 0.55] [--keep 20] [--need 5]
#
# A person with fewer than --need faces left after the check is not enrolled
# (exit 2). scripts/forget.py removes a person again.
import argparse
import json
import os

import numpy as np


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--faces", required=True)
    parser.add_argument("--people", required=True)
    # A face whose cosine to the mean of the others is below this is left out:
    # a blurred, side-on or mislabelled face would widen what counts as this person.
    parser.add_argument("--min", type=float, default=0.55)
    parser.add_argument("--keep", type=int, default=20)
    parser.add_argument("--need", type=int, default=5)
    # The person's Keycloak id, so a removal request can be matched to them.
    parser.add_argument("--id", default=None)
    args = parser.parse_args()

    with open(args.faces) as file:
        faces = json.load(file)
    vectors = np.array([f["vector"] for f in faces], dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    agree = []
    for i in range(len(faces)):
        others = vectors[np.arange(len(faces)) != i].mean(0)
        agree.append(float(vectors[i] @ (others / np.linalg.norm(others))))
    order = np.argsort(agree)[::-1]
    chosen = [i for i in order if agree[i] >= args.min][: args.keep]
    for i in order:
        mark = "keep" if i in chosen else "drop"
        print(f"{mark}  {agree[i]:.2f}  {faces[i]['labeled_by']:5s}  {faces[i]['taken_at'][:10]}  {faces[i]['name']}")

    if len(chosen) < args.need:
        print(f"{args.name}: only {len(chosen)} of {len(faces)} faces agree, {args.need} needed; not enrolled")
        raise SystemExit(2)

    people = {"people": []}
    if os.path.exists(args.people):
        with open(args.people) as file:
            people = json.load(file)
    people["people"] = [p for p in people["people"] if p["name"] != args.name]
    people["people"].append(
        {
            "name": args.name,
            "id": args.id,
            "source": "gallery.winlab.tw",
            "files": [{"photo": faces[i]["photo"], "face": faces[i]["face"], "name": faces[i]["name"]} for i in chosen],
            "vectors": [[round(float(v), 6) for v in vectors[i]] for i in chosen],
        }
    )
    tmp = args.people + ".tmp"
    with open(tmp, "w") as file:
        json.dump(people, file)
    os.replace(tmp, args.people)
    print(f"{args.name}: {len(chosen)} of {len(faces)} faces enrolled")


if __name__ == "__main__":
    main()
