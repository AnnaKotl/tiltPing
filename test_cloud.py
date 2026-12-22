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
