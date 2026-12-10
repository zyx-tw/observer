import unittest

import numpy as np

from observer.vision import People


class PeopleTest(unittest.TestCase):
    def test_names_the_closest_above_threshold(self):
        a = np.zeros(512, np.float32)
        a[0] = 1
        b = np.zeros(512, np.float32)
        b[1] = 1
        people = People([{"name": "A", "vectors": [a.tolist()]}], threshold=0.45)
        self.assertEqual(people.name(a)[0], "A")
        self.assertIsNone(people.name(b)[0])
        self.assertEqual(People([], 0.45).name(a), (None, 0.0))


if __name__ == "__main__":
    unittest.main()
