import os
import tempfile
import unittest

from observer.app import review_file


class ReviewFileTest(unittest.TestCase):
    def test_serves_only_plain_names_inside_the_folder(self):
        with tempfile.TemporaryDirectory() as data:
            os.makedirs(os.path.join(data, "review"))
            for name in ("index.html", "p1_0.jpg"):
                open(os.path.join(data, "review", name), "w").close()
            open(os.path.join(data, "people.json"), "w").close()
            self.assertEqual(review_file(data, "index.html"), os.path.join(data, "review", "index.html"))
            self.assertEqual(review_file(data, "p1_0.jpg"), os.path.join(data, "review", "p1_0.jpg"))
            for name in ("missing.jpg", "../people.json", "..", "people.json", "a.json", "A.jpg", ".hidden.jpg", "x/y.jpg"):
                self.assertIsNone(review_file(data, name), name)


if __name__ == "__main__":
    unittest.main()
