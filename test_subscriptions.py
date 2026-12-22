import unittest
from unittest.mock import AsyncMock

import subscriptions as s
from monitor import Store
from sites import Item


class Scans(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Store(":memory:").db
        self.addCleanup(self.db.close)
        self.rule = {
            "name": "TX16S",
            "any": ["TX16S"],
            "enabled": True,
            "sources": ["olx"],
            "interval": 60,
        }
        self.item = Item("olx/a", "TX16S", 5000, "https://www.olx.ua/a")
        self.fetch = AsyncMock(return_value=[self.item])
        s.setup(self.db, 1, [self.rule], 0)
        self.db.execute("INSERT INTO members VALUES(2,'test','member')")

    async def run_at(self, now):
        await s.cycle(self.db, 1, now, self.fetch)
        return self.db.execute("SELECT uid,payload FROM deliveries").fetchall()

    async def test_paused_source_skips_existing_and_manual_jobs(self):
        rule = dict(self.rule, sources=["olx", "shafa"], shafa=["test"])
        self.assertEqual(list(s.pages(rule)), list(s.pages(self.rule)))
        self.assertEqual(list(s.pages(dict(self.rule, sources=["shafa"]))), [])
        s.save_rule(self.db, 1, rule, 0, manual=True)
        messages = await self.run_at(0)
        self.assertNotIn("Shafa", messages[0][1])
        await self.run_at(3600)
        self.assertEqual(
            [call.args[0] for call in self.fetch.await_args_list], ["olx", "olx"]
        )
        self.assertEqual(s.rules_for(self.db, 1)[0]["shafa"], ["test"])
        self.assertIsNone(
            self.db.execute("SELECT 1 FROM counters WHERE bucket='renders'").fetchone()
        )
        with self.assertRaisesRegex(ValueError, "на паузі"):
            s.save_rule(self.db, 1, dict(rule, sources=["shafa"]), 4000, manual=True)

    async def test_old_shafa_only_subscription_does_not_retry_or_spend_quota(self):
        import json

        raw = json.dumps(dict(self.rule, sources=["shafa"]))
        self.db.execute("UPDATE subs SET cfg=?, preview=1", (raw,))
        self.assertEqual(await self.run_at(1), [])
        self.fetch.assert_not_called()
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM counters").fetchone()[0], 0
        )
        cfg, due, preview, report = self.db.execute(
            "SELECT cfg,due,preview,report FROM subs"
        ).fetchone()
        self.assertEqual(raw, cfg)
        self.assertGreater(due, 1)
        self.assertFalse(preview)
        self.assertIn("Shafa на паузі", report)

    async def test_primary_and_secondary(self):
        self.assertEqual(await self.run_at(0), [])
        s.save_rule(self.db, 2, dict(self.rule, interval=30), 1)
        self.assertEqual([u for u, _ in await self.run_at(1)], [2])
        self.assertEqual(self.fetch.await_count, 1)
        await self.run_at(1800)
        self.assertEqual(self.fetch.await_count, 1)
        self.fetch.return_value = [Item("olx/a", "TX16S", 4000, self.item.url)]
        messages = await self.run_at(3602)
        self.assertEqual(self.fetch.await_count, 2)
        self.assertEqual([u for u, _ in messages], [2, 1, 2])
        self.assertIn("Зниження", messages[1][1])
        s.save_rule(self.db, 2, dict(self.rule, enabled=False), 3700)
        self.assertEqual([u for u, _ in await self.run_at(3700)], [1])
        with self.assertRaises(ValueError):
            s.save_rule(self.db, 2, dict(self.rule, sources=["tg"]), 3800)

    async def test_pause_mid_scan(self):
        async def pause(*args):
            s.save_rule(self.db, 1, dict(self.rule, enabled=False), 10)
            return [self.item]

        await s.cycle(self.db, 1, 0, pause)
        self.assertEqual(self.db.execute("SELECT count(*) FROM seen").fetchone()[0], 0)

    async def test_unavailable(self):
        self.fetch.side_effect = TimeoutError()
        s.save_rule(self.db, 1, self.rule, 1, True)
        self.assertIn("недоступно", (await self.run_at(1))[0][1])
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM initialized").fetchone()[0], 0
        )

    def test_owner_migration(self):
        s.setup(self.db, 1, [], 5)
        self.assertEqual(len(s.rules_for(self.db, 1)), 1)
        with self.assertRaises(ValueError):
            s.setup(self.db, 2, [], 5)

    async def test_failed_site_keeps_dated_matches_without_alerting(self):
        await self.run_at(10000)
        self.fetch.side_effect = TimeoutError()
        self.assertFalse(await self.run_at(15000))
        report, results = self.db.execute("SELECT report,results FROM subs").fetchone()
        import json

        self.assertIn("недоступно", report)
        self.assertIn("Збережено", json.loads(results)[0])
        self.fetch.side_effect = None
        self.fetch.return_value = [Item("olx/b", "Other item", 1000, self.item.url)]
        self.assertFalse(await self.run_at(20000))
        report, results = self.db.execute("SELECT report,results FROM subs").fetchone()
        self.assertNotIn("недоступно", report)
        self.assertEqual(results, "[]")
        self.assertEqual(self.db.execute("SELECT count(*) FROM seen").fetchone()[0], 1)

    async def test_budget_first_and_unknown_kept(self):
        self.fetch.return_value = [
            Item("olx/b", "TX16S", None, "https://www.olx.ua/b"),
            self.item,
        ]
        s.save_rule(self.db, 2, dict(self.rule, budget_uah=6000), 1)
        msg = (await self.run_at(1))[0][1]
        self.assertLess(msg.index(self.item.url), msg.index("https://www.olx.ua/b"))
        self.assertIn("уточнення", msg)

    async def test_multiple_slugs_do_not_repeat_drop(self):
        s.save_rule(self.db, 1, dict(self.rule, olx=["tx16s", "tx-16s"]), 0)
        await self.run_at(0)
        self.fetch.return_value = [Item("olx/a", "TX16S", 4000, self.item.url)]
        notifications = await self.run_at(3600)
        self.assertEqual(len(notifications), 1)
        self.assertIn("було 5 000", notifications[0][1])

    async def test_failed_then_recovered(self):
        self.fetch.side_effect = TimeoutError()
        for i in range(3):
            await self.run_at(i * 3600)
        self.fetch.side_effect = None
        notes = await self.run_at(10800)
        self.assertEqual(len(notes), 2)
        self.assertIn("Повторю за розкладом", notes[0][1])
        self.assertIn("відновлено", notes[1][1])
