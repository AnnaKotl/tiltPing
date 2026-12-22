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
