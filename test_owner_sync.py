import unittest
import owner_sync as sync


class Personal(unittest.TestCase):
    def setUp(self):
        self.store = sync.FolderStore(":memory:")
        self.addCleanup(self.store.db.close)
        self.record = dict(name="TX16S", any=["TX16S"], id=1, interval=60, enabled=True)

    def test_shared_pass_keeps_slow_alert(self):
        rules = {1: self.record, 2: dict(self.record, id=2, name="Other", interval=180)}
        self.store.plan(rules, 12 * 3600 + 1080)
        self.store.release(True)
        self.assertFalse(self.store.plan(rules, 12 * 3600 + 2880))
        active = self.store.plan(rules, 12 * 3600 + 4680)
        self.store.telegram(active, "demo1", 10, 1, "TX16S")
        self.store.release(True)
        self.assertEqual(
            self.store.db.execute("SELECT count(*) FROM queue").fetchone()[0], 1
        )
        self.store.plan(rules, 12 * 3600 + 11880)
        self.store.release(True)
        self.assertEqual(
            self.store.db.execute("SELECT count(*) FROM queue").fetchone()[0], 2
        )

    def test_allowlist(self):
        rules, job = sync.validate(
            dict(
                paused=False,
                rules=[
                    dict(
                        self.record,
                        photo_price_groups=["external"],
                        url="https://example.org",
                    )
                ],
                history=[1, 1, 14],
            ),
            {"TX16S": {"photo_price_groups": ["local"]}},
        )
        self.assertEqual(rules[1]["photo_price_groups"], ["local"])
        self.assertNotIn("url", rules[1])
        with self.assertRaises(ValueError):
            sync.validate(
                dict(paused=False, rules=[self.record], history=[1, 1, 100]), {}
            )
        self.assertEqual(sync.validate(dict(paused=True), {}), ({}, None))
