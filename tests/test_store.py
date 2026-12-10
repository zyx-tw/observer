import os
import tempfile
import unittest

from observer.store import Store


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.now = 1000.0
        self.store = Store(os.path.join(self.dir.name, "db"), clock=lambda: self.now)

    def tearDown(self):
        self.dir.cleanup()

    def test_session_open_find_close_expire(self):
        token = self.store.open("sid", "owner", 2000)
        self.assertEqual(self.store.find(token), ("sid", "owner"))
        self.assertIsNone(self.store.find("other"))
        self.now = 2001
        self.assertIsNone(self.store.find(token))
        token = self.store.open("sid", "owner", 3000)
        self.store.close(token)
        self.assertIsNone(self.store.find(token))

    def test_only_a_hash_is_kept(self):
        token = self.store.open("sid", "owner", 2000)
        rows = self.store.db.execute("select hash from sessions").fetchall()
        self.assertNotIn(token, [r[0] for r in rows])

    def test_spend_once(self):
        self.assertTrue(self.store.spend("j", 1100))
        self.assertFalse(self.store.spend("j", 1100))
        self.now = 1200
        self.assertTrue(self.store.spend("j", 1300))


if __name__ == "__main__":
    unittest.main()
