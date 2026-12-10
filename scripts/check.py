# Name the faces in saved frames with the enrolled people, to set the
# threshold: python3 scripts/check.py people.json models/ frame.jpg ...
import json
import sys

import cv2

from observer.vision import Faces, People

with open(sys.argv[1]) as file:
    people = People(json.load(file)["people"], threshold=0.0)
faces = Faces(sys.argv[2])
for path in sys.argv[3:]:
    image = cv2.imread(path)
    for face in faces.find(image):
        name, score = people.name(face["vector"])
        width = face["box"][2] - face["box"][0]
        print(f"{path}  {name}  cos {score:.3f}  width {width:.0f}px  det {face['score']:.2f}")
