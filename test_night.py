import asyncio
import json
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

import batch
import cloud
import monitor
import owner_sync
import pilot
import subscriptions as sub
from sites import Item


def kyiv(hour, minute=0, date="2026-12-23"):
    return int(
        datetime.fromisoformat(date)
        .replace(hour=hour, minute=minute, tzinfo=monitor.KYIV)
        .timestamp()
    )


class Night(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = monitor.Store(":memory:").db
        self.addCleanup(self.db.close)
        self.rule = dict(
            name="TX16S",
            any=["TX16S"],
            enabled=True,
            interval=60,
            sources=["tg", "olx"],
        )
        sub.setup(self.db, 1, [self.rule], 0)
        pilot.setup(self.db)
        self.service = cloud.Service(self.db, 1)
        self.local = owner_sync.FolderStore(":memory:")
        self.addCleanup(self.local.db.close)
        self.rules = {1: dict(self.rule, id=1)}
        self.stop = Mock()
        self.stop.exists.return_value = False

    def test_kyiv_boundaries_and_dst(self):
        for date in ["2026-12-23", "2026-07-15", "2026-03-29", "2026-10-25"]:
            start, end = kyiv(1, date=date), kyiv(8, date=date)
            for ts, expected in [
                (start - 1, 0),
                (start, end),
                (end - 1, end),
                (end, 0),
            ]:
                self.assertEqual(monitor.digest_due(ts), expected)

    def record(self, now, *items):
        row = self.db.execute("SELECT id,uid,cfg,preview,rev FROM subs").fetchone()
        sub.record(self.db, 1, row, {("olx", "page"): items}, now)

    def card(self, now, posted_at=None):
        rules = self.local.plan(self.rules, now)
        self.local.telegram(
            rules,
            "demo1",
            91,
            123,
            "TX16S 6800 грн private_seller_text",
            posted_at=posted_at,
        )
        self.local.release(True)
        sid, morning, text = self.local.db.execute("SELECT * FROM nightbox").fetchone()
        self.assertNotIn("private_seller_text", text)
        return [sid, morning, text]

    async def test_one_packet_across_restart_and_duplicate_upload(self):
        self.record(kyiv(0))
        self.record(kyiv(1), Item("olx/1", "TX16S", 7200, "https://www.olx.ua/1"))
        self.record(kyiv(4), Item("olx/1", "TX16S", 6800, "https://www.olx.ua/1"))
        card = self.card(kyiv(5))
        self.assertEqual(
            self.local.db.execute("SELECT count(*) FROM queue").fetchone()[0], 0
        )
        for _ in range(2):
            cloud.accept_cards(self.db, 1, [card], kyiv(5))
        sub.setup(self.db, 1, [], kyiv(6))
        self.assertIsNone(self.service.next_message(set(), kyiv(8) - 1))
        self.assertEqual(len(self.service.next_message(set(), kyiv(8))[1]), 3)
        with (
            patch("cloud.time.time", return_value=kyiv(8)),
            patch("monitor.api") as send,
        ):
            self.service.mail_event.set()
            task = asyncio.create_task(self.service.deliver())
            try:
                for _ in range(100):
                    if not self.db.execute("SELECT 1 FROM deliveries").fetchone():
                        break
                    await asyncio.sleep(0.01)
                self.assertIsNone(self.service.next_message(set(), kyiv(8)))
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            send.assert_called_once()
            payload = send.call_args.args[1]
            self.assertEqual(payload["chat_id"], 1)
            text = payload["text"]
            for part in (
                "За ніч",
                "було 7 200",
                "https://www.olx.ua/1",
                "https://t.me/demo1/91",
            ):
                self.assertIn(part, text)
            self.assertTrue(monitor.listing_entities(text))
        cloud.accept_cards(self.db, 1, [card], kyiv(9))
        self.assertIsNone(self.service.next_message(set(), kyiv(9)))

    def test_interactive_results_and_pending_delivery_at_boundary(self):
        self.record(kyiv(0))
        item = Item("olx/1", "TX16S", 7200, "https://www.olx.ua/1")
        self.record(kyiv(0, 59), item)
        self.assertIsNone(self.service.next_message(set(), kyiv(1)))
        self.db.execute("UPDATE subs SET preview=1")
        self.record(kyiv(2), item)
        reply = self.service.next_message(set(), kyiv(3))
        self.assertIn("сайти", reply[3])
        self.assertIsNone(reply[-1])
        sub.save_rule(self.db, 1, dict(self.rule, enabled=False), kyiv(5))
        self.assertIsNone(self.service.next_message(set(), kyiv(8)))

    def test_long_digest_and_no_guest_leak(self):
        for i in range(20):
            self.db.execute(
                "INSERT INTO deliveries(uid,sub,payload,morning) VALUES(1,1,?,?)",
                ("📍" * 250 + str(i), kyiv(8)),
            )
        self.db.execute(
            "INSERT INTO deliveries(uid,payload,morning) VALUES(2,'guest',?)",
            (kyiv(8),),
        )
        keys, text = cloud.digest_page(self.db, 1, kyiv(8))
        self.assertNotIn("guest", text)
        self.assertLess(len(keys), 20)
        self.assertLessEqual(len(text.encode("utf-16-le")), 8000)
        self.assertIn("guest", self.service.next_message({1}, kyiv(8))[3])
        self.db.execute("INSERT INTO settings VALUES('stop','1')")
        self.assertIsNone(self.service.next_message(set(), kyiv(8)))

    async def test_late_reader_is_grouped_and_retries_safely(self):
        card = self.card(kyiv(10), kyiv(5))
        self.assertEqual(card[1], kyiv(8))
        with patch(
            "owner_sync.pull", side_effect=[TimeoutError(), {"accepted": 1}]
        ) as pull:
            self.assertFalse(await self.local.upload(None, self.stop))
            self.assertTrue(await self.local.upload(None, self.stop))
            self.assertEqual(pull.call_args_list[0], pull.call_args_list[1])
            self.assertFalse(self.local.db.execute("SELECT * FROM nightbox").fetchall())
        cloud.accept_cards(self.db, 1, [card], kyiv(10))
        self.assertIn("За ніч", self.service.next_message(set(), kyiv(10))[3])

    async def test_reader_rejects_bad_card_and_respects_owner(self):
        card = self.card(kyiv(2))
        self.db.execute("INSERT INTO members VALUES(2,'guest','member')")
        sid = sub.save_rule(self.db, 2, dict(self.rule, sources=["olx"]), kyiv(2))
        with (
            patch.dict("os.environ", READER_SECRET="fixture"),
            patch("cloud.time.time", return_value=kyiv(3)),
        ):
            req = Mock(headers={"Authorization": "Bearer fixture"})
            req.json = AsyncMock(
                return_value={"cards": [card, [1, kyiv(8), "https://other.invalid"]]}
            )
            with self.assertRaises(web.HTTPBadRequest):
                await self.service.reader(req)
            self.assertFalse(self.db.execute("SELECT * FROM deliveries").fetchall())
            req.json = AsyncMock(return_value={"cards": [[sid, *card[1:]], card]})
            result = await self.service.reader(req)
            self.assertEqual(json.loads(result.body)["accepted"], 2)
            self.assertEqual(
                self.db.execute("SELECT uid,sub FROM deliveries").fetchall(), [(1, 1)]
            )

    async def test_local_retry_stays_quiet_but_manual_history_can_pass(self):
        self.local.add("automatic")
        self.local.add("requested")
        send = Mock()
        with (
            patch("batch.time.time", return_value=kyiv(4)),
            patch("batch.asyncio.sleep", new=AsyncMock()),
        ):
            await batch.flush(self.local, self.stop, send, quiet_hours=True)
            send.assert_not_called()
            await batch.flush(self.local, self.stop, send, after=1)
            send.assert_called_once_with("requested")
