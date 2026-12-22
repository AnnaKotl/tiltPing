import json
import unittest
from unittest.mock import patch

import monitor
import subscriptions
from sites import Item


def styled(text):
    encoded = text.encode("utf-16-le")
    return [
        (
            e["type"],
            encoded[e["offset"] * 2 : (e["offset"] + e["length"]) * 2].decode(
                "utf-16-le"
            ),
        )
        for e in monitor.listing_entities(text)
    ]


class Presentation(unittest.TestCase):
    def setUp(self):
        self.radio = {"name": "TX16S", "any": ["TX16S"], "budget_uah": 12000}

    def listing(self, title, price, **kwargs):
        return monitor.alert(
            self.radio, Item("olx/123", title, price, "https://www.olx.ua/a"), **kwargs
        )

    def test_kit_and_accessories(self):
        text = self.listing("TX16S MK3 MAX з кейсом", 11000)
        self.assertTrue(text.startswith("📍 "))
        self.assertEqual(
            styled(text), [("bold", "TX16S MK3 MAX з кейсом"), ("bold", "11 000 грн")]
        )
        for title in [
            "Чохол для TX16S",
            "Модуль ELRS підходить до TX16S",
            "TX16S на запчастини",
            "Шукаю TX16S",
            "TX16S продано",
        ]:
            note = self.listing(title, 3500)
            self.assertTrue(note.startswith("▫️"), title)
            self.assertIn(("underline", "Потрібно уточнити"), styled(note))
            self.assertNotIn("у межах бюджету", note)

    def test_threshold_specific_to_radio(self):
        for n in [1, 900, 1000]:
            note = self.listing("TX16S", n)
            self.assertIn("можливо, запчастина", note)
            self.assertIn(("italic", "TX16S"), styled(note))
        battery = monitor.alert(
            {"name": "Акум", "any": ["18650"]},
            Item("prom/42", "Samsung 18650", 180, "https://prom.ua/x"),
        )
        self.assertTrue(battery.startswith("📍"))
        self.assertNotIn("запчастина", battery)

    def test_utf16_after_emoji_and_dates(self):
        text = (
            "🛒 Перші збіги\n\n22.12 13:00 · "
            + self.listing("TX16S", None)
            + "\n\n"
            + self.listing("TX16S ELRS", 7500)
            + " · було 8 000 ₴"
        )
        self.assertEqual(
            styled(text),
            [
                ("italic", "TX16S"),
                ("underline", monitor.UNKNOWN),
                ("bold", "TX16S ELRS"),
                ("bold", "7 500 грн"),
            ],
        )
        self.assertEqual(styled("Звичайний текст\n/menu"), [])

    def test_private_post_and_price_drop(self):
        text = monitor.alert(
            self.radio,
            Item(
                "tg/demo1/7",
                "TX16S MKII ELRS <a>https://example.org</a>",
                6900,
                "https://t.me/demo1/7",
            ),
        )
        self.assertIn(("bold", "TX16S MKII ELRS"), styled(text))
        self.assertNotIn("example.org", text)
        self.assertNotIn("📍", self.listing("TX16S", 6800, stale=True))
        self.assertNotIn("📍", self.listing("TX16S", 6800, repeated=True))
        drop = self.listing("TX16S", 6000, drop=True).replace(
            "\n", " · було 7 500 ₴\n", 1
        )
        self.assertEqual(styled(drop), [("bold", "TX16S"), ("bold", "6 000 грн")])

    def test_format_at_api_boundary(self):
        with (
            patch.dict(monitor.os.environ, BOT_TOKEN="fixture"),
            patch("monitor.build_opener") as opener,
        ):
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = '{"ok":true,"result":true}'
            for method in ("sendMessage", "editMessageText"):
                text = self.listing("TX16S", 6800)
                monitor.api(method, {"chat_id": 1, "text": text})
                req = opener.return_value.open.call_args.args[0]
                body = json.loads(req.data)
                self.assertEqual(body["entities"], monitor.listing_entities(text))
                self.assertNotIn("parse_mode", body)
                self.assertTrue(body["text"].endswith("https://www.olx.ua/a"))

    def test_budget_does_not_promote_parts(self):
        db = monitor.Store(":memory:").db
        self.addCleanup(db.close)
        subscriptions.setup(db, 1, [self.radio], 1)
        row = db.execute("SELECT id,uid,cfg,preview,rev FROM subs").fetchone()
        items = [
            Item("olx/1", "TX16S", 900, "https://www.olx.ua/a"),
            Item("olx/2", "TX16S MK2", 7500, "https://www.olx.ua/b"),
        ]
        subscriptions.record(db, 1, row, {("olx", "x"): items}, 1)
        results = json.loads(db.execute("SELECT results FROM subs").fetchone()[0])
        self.assertTrue(results[0].startswith("📍"))
        self.assertIn("запчастина", results[1])
