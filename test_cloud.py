import os
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

import cloud
import monitor
import pilot
import subscriptions as sub


class Endpoint(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(
            os.environ,
            WEBHOOK_SECRET="webhook",
            CLOCK_SECRET="clock",
            READER_SECRET="reader",
        )
        env.start()
        self.addCleanup(env.stop)
        self.db = monitor.Store(":memory:").db
        sub.setup(self.db, 1, [{"name": "A1", "any": ["air65"], "enabled": False}], 1)
        pilot.setup(self.db)
        self.db.execute("INSERT INTO members VALUES(2,'user','member')")
        sub.save_rule(
            self.db, 2, {"name": "Other", "any": ["air75"], "enabled": False}, 1
        )
        self.app = cloud.Service(self.db, 1)
        self.client = TestClient(TestServer(self.app.app()))
        self.api = patch("monitor.api").start()
        self.addCleanup(patch.stopall)
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_separate_roles(self):
        for path in ("/reader", "/tick", "/bot"):
            self.assertEqual((await self.client.post(path, json={})).status, 403)
        self.assertEqual((await self.client.get("/status")).status, 403)
        res = await self.client.post(
            "/reader", json={}, headers={"Authorization": "Bearer clock"}
        )
        self.assertEqual(res.status, 403)
        res = await self.client.post(
            "/reader", json={}, headers={"Authorization": "Bearer reader"}
        )
        self.assertEqual([x["name"] for x in (await res.json())["rules"]], ["A1"])
        self.assertEqual(
            (
                await self.client.post(
                    "/tick", headers={"Authorization": "Bearer clock"}
                )
            ).status,
            202,
        )

    async def test_schedule_recovery(self):
        import time

        service = cloud.Service(self.db, 1)
        service.catch_up()
        self.assertFalse(service.scan_event.is_set())
        self.db.execute(
            "UPDATE subs SET cfg=json_set(cfg,'$.enabled',1), due=?",
            (int(time.time()) + 600,),
        )
        service.catch_up()
        self.assertFalse(service.scan_event.is_set())
        self.db.execute("UPDATE subs SET due=0")
        self.db.execute("INSERT INTO settings VALUES('stop','1')")
        service.catch_up()
        self.assertFalse(service.scan_event.is_set())
        self.db.execute("DELETE FROM settings WHERE k='stop'")
        service.busy = True
        service.catch_up()
        self.assertFalse(service.scan_event.is_set())
        service.busy = False
        service.catch_up()
        self.assertTrue(service.scan_event.is_set())
        service.scan_event.clear()
        self.assertIsNone(sub.settings(self.db, "tick"))

    async def test_webhook_idempotent(self):
        import asyncio

        data = {
            "update_id": 7,
            "message": {
                "from": {"id": 1},
                "chat": {"id": 1, "type": "private"},
                "text": "/menu",
            },
        }
        for _ in range(2):
            r = await self.client.post(
                "/bot",
                json=data,
                headers={"X-Telegram-Bot-Api-Secret-Token": "webhook"},
            )
            self.assertEqual(r.status, 200)
        await asyncio.sleep(0.05)
        self.api.assert_called_once()
        self.assertEqual(self.api.call_args.args[1]["chat_id"], 1)

    async def test_activation_through_webhook(self):
        import asyncio
        import json
        import time

        from sites import Item

        async def post(update, value, callback=False):
            sender = {"id": 2}
            msg = {"chat": {"id": 2, "type": "private"}, "from": sender, "text": value}
            payload = {"update_id": update}
            if callback:
                dialog = json.loads(
                    self.db.execute("SELECT data FROM dialogs WHERE uid=2").fetchone()[
                        0
                    ]
                )
                self.assertIn(value, dialog["allowed"])
                msg["message_id"] = 42
                payload["callback_query"] = {
                    "id": "test",
                    "from": sender,
                    "data": dialog["nonce"] + ":" + value,
                    "message": msg,
                }
            else:
                payload["message"] = msg
            resp = await self.client.post(
                "/bot",
                json=payload,
                headers={"X-Telegram-Bot-Api-Secret-Token": "webhook"},
            )
            self.assertEqual(resp.status, 200)

        now = int(time.time())
        for site, url in sub.pages({"any": ["Air65"]}):
            item = Item(site + "/a", "Air65", 3400, "https://example.org/" + site)
            self.db.execute(
                "INSERT INTO cache VALUES(?,?,?)",
                (url, now, json.dumps([item.__dict__])),
            )
        for index, (text, button) in enumerate(
            [
                ("/new", False),
                ("custom", True),
                ("Mini", False),
                ("Air65", False),
                ("skip", True),
                ("4000", False),
                ("every30", True),
                ("activate", True),
            ]
        ):
            await post(index, text, button)
        for _ in range(100):
            if any(
                "OLX · 1" in call.args[1].get("text", "")
                for call in self.api.call_args_list
            ):
                break
            await asyncio.sleep(0.01)
        report = self.db.execute(
            "SELECT report FROM subs WHERE name='Mini' AND uid=2"
        ).fetchone()[0]
        self.assertNotIn("Shafa", report)
        for site in ("OLX", "Prom"):
            self.assertIn(site + " · 1", report)
        self.assertTrue(
            any("OLX · 1" in c.args[1]["text"] for c in self.api.call_args_list)
        )
        self.assertTrue(all(c.args[1]["chat_id"] == 2 for c in self.api.call_args_list))
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM history_jobs").fetchone()[0], 0
        )

    async def test_failed_alert_does_not_block_other_chats(self):
        import asyncio

        self.api.side_effect = [TimeoutError(), True]
        pilot.notify(self.db, 1, "one")
        pilot.notify(self.db, 2, "two")
        self.app.mail_event.set()
        for _ in range(100):
            if not self.db.execute("SELECT 1 FROM deliveries WHERE uid=2").fetchone():
                break
            await asyncio.sleep(0.01)
        self.assertEqual(
            self.db.execute("SELECT uid,attempts FROM deliveries").fetchall(), [(1, 1)]
        )
        self.db.execute("UPDATE deliveries SET attempts=5")
        self.assertIsNone(self.app.next_message(set()))
