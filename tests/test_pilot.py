import itertools
import os
import unittest
from unittest.mock import patch

import monitor
import pilot
import subscriptions as sub


class PrivateBot(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, BOT_USERNAME="example_bot")
        env.start()
        self.addCleanup(env.stop)
        self.db = monitor.Store(":memory:").db
        self.addCleanup(self.db.close)
        sub.setup(self.db, 1, [{"name": "TX16S", "any": ["tx16s"], "enabled": True}], 1)
        pilot.setup(self.db)
        self.ids = itertools.count()
        self.now = 10

    def msg(self, text, who=1, button=False, group=False):
        msg = {
            "chat": {"id": who, "type": "group" if group else "private"},
            "from": {"id": who, "first_name": "Test"},
            "text": text,
        }
        event = {"update_id": next(self.ids)}
        if button:
            data = self.db.execute(
                "SELECT data FROM dialogs WHERE uid=?", (who,)
            ).fetchone()
            import json

            nonce = json.loads(data[0])["nonce"]
            event["callback_query"] = {
                "message": msg,
                "data": nonce + ":" + text,
                "id": "abc",
            }
            event["callback_query"]["from"] = msg["from"]
        else:
            event["message"] = msg
        self.last = event
        with self.db:
            return pilot.handle(self.db, event, 1, self.now)

    def tap(self, k, who=1):
        return self.msg(k, who, True)

    def invite(self):
        self.msg("/admin")
        return "/start " + self.tap("invite")["text"].split("?start=")[1]

    def approve(self):
        self.msg(self.invite(), 2)
        self.msg("/admin")
        self.tap("approve2")

    def test_acl(self):
        self.assertIsNone(self.msg("/admin", 2))
        self.assertIsNone(self.msg("/menu", 1, group=True))
        invite = self.invite()
        self.assertIn("Запит", self.msg(invite, 2)["text"])
        self.assertIsNone(self.msg(invite, 3))
        self.assertIsNone(self.msg("/menu", 2))
        self.msg("/admin")
        self.tap("approve2")
        self.assertNotIn("TX16S", str(self.msg("/menu", 2)))
        self.assertNotIn("Запрошення", str(self.msg("/admin", 2)))
        self.assertIn("застаріло", self.tap("rule1", 2)["text"])
        self.msg("/admin")
        self.tap("remove2")
        self.tap("confirm2")
        self.assertIsNone(self.msg("/menu", 2))

    def test_expiry(self):
        invite = self.invite()
        self.now += 86401
        self.assertIsNone(self.msg(invite, 2))

    def test_owner_and_restart(self):
        self.msg("/new")
        self.tap("custom")
        self.msg("Акум")
        self.msg("18650,21700")
        self.tap("skip")
        self.msg("900")
        self.tap("every180")
        self.tap("activate")
        self.assertIsNone(pilot.handle(self.db, self.last, 1, self.now))
        self.assertEqual(sub.rules_for(self.db, 1)[1]["interval"], 180)
        self.assertIn("Акум", str(self.msg("/restart")))
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM history_jobs").fetchone()[0], 1
        )
        self.tap("rule2")
        self.tap("pause")
        self.assertFalse(sub.rules_for(self.db, 1)[1]["enabled"])

    def test_sharing(self):
        self.approve()
        self.msg("/menu")
        self.tap("rule1")
        token = self.tap("share")["text"].split("?start=")[1]
        start = "/start " + token
        self.assertIsNone(self.msg(start, 3))
        self.msg(start, 2)
        self.tap("every30", 2)
        self.tap("activate", 2)
        r = sub.rules_for(self.db, 2)[0]
        self.assertNotIn("tg", r["sources"])
        self.assertEqual(r["interval"], 30)
        self.assertEqual(sub.rules_for(self.db, 1)[0]["interval"], 60)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM history_jobs").fetchone()[0], 0
        )
        self.assertIn("застаріло", self.tap("days1", 2)["text"])

    def test_guest_template(self):
        self.approve()
        self.msg("/new", 2)
        self.tap("preset1", 2)
        self.tap("none", 2)
        self.tap("every10080", 2)
        self.assertNotIn("Shafa", str(self.tap("sources", 2)))
        self.tap("source_prom", 2)
        self.tap("source_prom", 2)
        self.tap("review", 2)
        self.tap("activate", 2)
        self.assertEqual(sub.rules_for(self.db, 2)[0]["sources"], ["olx", "prom"])
        self.msg("/menu", 2)
        self.tap("suggest", 2)
        self.msg("Molicel 21700", 2)
        self.assertIn(
            "Test · ID 2",
            self.db.execute(
                "SELECT payload FROM deliveries WHERE uid=1 ORDER BY id DESC"
            ).fetchone()[0],
        )

    def test_private_retry(self):
        self.approve()
        self.db.execute("UPDATE deliveries SET attempts=5")
        self.assertIn("Повторити доставку", str(self.msg("/stats", 2)))
        self.tap("retry", 2)
        self.assertEqual(
            self.db.execute("SELECT attempts FROM deliveries WHERE uid=2").fetchone()[
                0
            ],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT attempts FROM deliveries WHERE uid=1").fetchone()[
                0
            ],
            5,
        )

    def test_owner_stop_and_resume(self):
        self.msg("/admin")
        self.tap("stop")
        self.assertTrue(sub.settings(self.db, "stop"))
        self.tap("stop")
        self.assertFalse(sub.settings(self.db, "stop"))
