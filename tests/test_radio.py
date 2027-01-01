import json
import unittest

import cloud
import monitor
import owner_sync
import searches
import subscriptions as sub
from tests import test_pilot
from sites import Item


def rule(model="TX12", generation="", protocol=""):
    return dict(
        name=model,
        any=monitor.RADIOS[model],
        radio=dict(model=model, generation=generation, protocol=protocol),
    )


def note(r, title, price=5900):
    return monitor.alert(r, Item("tg/test1/34", title, price, "https://t.me/test1/34"))


class RadioTests(unittest.TestCase):
    def test_model_spelling(self):
        for model, titles in {
            "TX16S": ["ТХ-16С", "TX 16s", "RadioMasterTX16SMKII"],
            "TX15": ["Тx-15", "TX 15 Max"],
            "TX12": ["ТХ12", "tx-12MKII"],
            "Boxer": ["Боксер", "Boxer Crush"],
            "Pocket": ["Покет", "Pocket", "Покєт"],
        }.items():
            for title in titles:
                self.assertEqual(
                    [m for m in monitor.RADIOS if monitor.matches(rule(m), title)],
                    [model],
                )
        for title in (
            "TX120",
            "TX1500",
            "TX16S2",
            "RadioMaster ELRS",
            "PocketBook",
            "Боксерські рукавиці",
        ):
            self.assertFalse(
                any(monitor.matches(rule(m), title) for m in monitor.RADIOS)
            )

    def test_generation_and_protocol(self):
        r = rule(generation="MK2", protocol="ELRS")
        for title in (
            "TX12 Mark II ExpressLRS",
            "ТХ12 МК-2 ЕЛРС",
            "TX12MKII ELRS",
            "TX12 mk2 ЄЛРС",
            "TX12 МКІІ ELRS",
        ):
            self.assertTrue(note(r, title).startswith("📍"), title)
        text = note(r, "TX12 M2")
        self.assertIn("не вказано покоління", text)
        self.assertIn("не вказано модуль", text)
        self.assertNotIn("ELRS", text.splitlines()[0])
        self.assertNotIn("MK2", text.splitlines()[0])
        for title in (
            "TX12 MKIII ELRS",
            "TX12 MK2 4в1",
            "TX12 MK2 без ELRS",
            "TX12 MK2 ELRS немає",
            "TX12 MK2 4-in-1 + зовнішній ELRS",
            "TX12 MK2 / Boxer ELRS",
            "TX12 MKII MKIII ELRS",
        ):
            self.assertTrue(monitor.matches(r, title))
            self.assertTrue(note(r, title).startswith("▫️"), title)
        self.assertTrue(note(rule(), "TX12 M2").startswith("📍"))

    def test_multiple_products_do_not_inherit_each_others_specs(self):
        msg = note(rule(), "TX12 та Boxer MAX MK3 AG01 ELRS")
        self.assertIn("Групове оголошення", msg)
        self.assertEqual(msg.splitlines()[0], "▫️ TX12 · ціна потребує уточнення")

    def test_telegram_delivery_order(self):
        store = owner_sync.FolderStore(":memory:")
        self.addCleanup(store.db.close)
        active = store.plan(
            {1: dict(rule(protocol="ELRS"), id=1, enabled=True, interval=60)},
            12 * 3600 + 1080,
        )
        for i, title in enumerate(("TX12", "TX12 ELRS", "TX12 4 в 1"), 1):
            store.telegram(active, "test1", i, 1, title + " 6500 грн")
        store.release(True)
        notes = [r[0] for r in store.db.execute("SELECT text FROM queue ORDER BY id")]
        self.assertEqual([s[0] for s in notes], ["📍", "▫", "▫"])
        self.assertIn("не вказано", notes[1])

    def test_protocol_absence(self):
        r = rule("Pocket", protocol="Без ELRS")
        for title in ("Пульт Pocket без ELRS", "RadioMaster Pocket 4IN1"):
            self.assertTrue(note(r, title).startswith("📍"), title)
        for title in ("RadioMaster Pocket", "Pocket ELRS", "Pocket 4in1 + ELRS"):
            self.assertTrue(note(r, title).startswith("▫️"))
        self.assertIn("Без ELRS", note(r, "Pocket без ELRS").splitlines()[0])
        self.assertTrue(
            note(rule("Boxer", protocol="4-in-1"), "Боксер 4 в 1").startswith("📍")
        )
        self.assertIn("уточни", note(rule("Boxer"), "Peugeot Boxer"))
        self.assertIn("уточни", note(rule("Pocket"), "DJI Osmo Pocket"))

    def test_cheap_parts(self):
        for model in monitor.RADIOS:
            r = rule(model)
            title = f"Тримач для {model}"
            self.assertIn("уточнити", note(r, title, 400))
            self.assertTrue(
                note(
                    dict(name="Тримач", any=[model], require=["тримач"]), title, 400
                ).startswith("📍")
            )
            self.assertTrue(note(r, f"Пульт {model} з кейсом", 7000).startswith("📍"))
            self.assertEqual(
                "запчастина" in note(r, f"Пульт {model}", 500), model == "TX16S"
            )

    def test_portable(self):
        r = rule("Pocket", "MK2", "ELRS")
        copy = searches.imported(searches.portable(dict(r, sources=["tg"], id=123)))
        self.assertEqual(copy, dict(r, enabled=False))
        self.assertEqual(list(sub.pages(copy)), list(sub.pages(rule("Pocket"))))
        self.assertTrue(
            all("mk2" not in url and "elrs" not in url for _, url in sub.pages(copy))
        )
        for override in (
            {"model": "fake"},
            {"protocol": "anything"},
            {"generation": "M2"},
            {"uid": 123},
        ):
            with self.assertRaises(ValueError):
                searches.imported(json.dumps(dict(r, radio={**r["radio"], **override})))
        with self.assertRaises(ValueError):
            searches.imported(json.dumps(dict(r, any=["holder"])))

    def test_order(self):
        db = monitor.Store(":memory:").db
        self.addCleanup(db.close)
        r = rule(generation="MK2", protocol="ELRS")
        sub.setup(db, 1, [r], 1)
        row = db.execute("SELECT id,uid,cfg,preview,rev FROM subs").fetchone()
        items = [
            Item("olx/" + str(i), title, price, "https://www.olx.ua/" + str(i))
            for i, (title, price) in enumerate(
                [("TX12", 2000), ("TX12 MK3 4in1", 1800), ("TX12 MK2 ELRS", 6000)]
            )
        ]
        sub.record(db, 1, row, {("olx", "x"): items}, 1)
        results = json.loads(db.execute("SELECT results FROM subs").fetchone()[0])
        self.assertEqual(len(results), 3)
        self.assertTrue(results[0].startswith("📍 TX12 MK2 ELRS"))
        sub.record(
            db,
            1,
            row,
            {("olx", "x"): [Item(i.key + "x", i.title, i.price, i.url) for i in items]},
            2,
        )
        notifications = [
            d[0] for d in db.execute("SELECT payload FROM deliveries ORDER BY id")
        ]
        self.assertEqual(notifications, results)


class RadioFlow(unittest.TestCase):
    setUp = test_pilot.PrivateBot.setUp
    msg = test_pilot.PrivateBot.msg
    tap = test_pilot.PrivateBot.tap
    approve = test_pilot.PrivateBot.approve
    invite = test_pilot.PrivateBot.invite

    def test_owner_and_edit(self):
        self.msg("/new")
        self.tap("radios")
        self.tap("model_TX12")
        self.tap("gen1")
        self.tap("proto1")
        self.msg("6400")
        self.tap("every180")
        self.tap("activate")
        base, new = sub.rules_for(self.db, 1)
        self.assertNotIn("radio", base)
        self.assertEqual(new["radio"], rule("TX12", "MK2", "ELRS")["radio"])
        self.assertEqual(new["budget_uah"], 6400)
        data = cloud.snapshot(self.db, 1, 10)
        rules, job = owner_sync.validate(data, {})
        self.assertEqual(rules[2]["radio"], new["radio"])
        self.assertEqual(job[1], 2)
        self.tap("versions")
        self.tap("gen0")
        self.tap("proto0")
        self.tap("save")
        current = sub.rules_for(self.db, 1)[1]
        self.assertEqual(current["radio"], rule()["radio"])
        self.assertEqual(current["budget_uah"], 6400)
        self.assertEqual(current["interval"], 180)
        self.tap("edit")
        self.msg("TX12")
        self.msg("тримач")
        self.msg("500")
        self.tap("save")
        part = sub.rules_for(self.db, 1)[1]
        self.assertNotIn("radio", part)
        self.assertTrue(note(part, "Тримач TX12", 400).startswith("📍"))

    def test_guest_and_sync(self):
        self.approve()
        self.msg("/new", 2)
        for action in (
            "radios",
            "model_Boxer",
            "gen0",
            "proto2",
            "none",
            "every60",
            "activate",
        ):
            self.tap(action, 2)
        guest = sub.rules_for(self.db, 2)[0]
        self.assertNotIn("tg", guest["sources"])
        self.assertEqual(guest["radio"], rule("Boxer", protocol="4-in-1")["radio"])
        self.assertNotIn("Boxer", str(cloud.snapshot(self.db, 1, 10)))

    def test_existing_search_preserved(self):
        self.msg("/new")
        self.tap("radios")
        self.tap("model_TX16S")
        self.tap("versions")
        self.tap("gen2")
        self.tap("proto1")
        self.tap("save")
        [only] = sub.rules_for(self.db, 1)
        self.assertEqual(only["radio"], rule("TX16S", "MK3", "ELRS")["radio"])
        self.assertEqual(only["id"], 1)
        self.assertEqual(only["any"], ["tx16s"])


class GroupedPrices(unittest.TestCase):
    def setUp(self):
        self.rule = dict(rule("TX16S"), budget_uah=12000, sources=["olx"])
        self.item = Item(
            "olx/a",
            "Пульти RadioMaster TX12 TX15 MAX TX16S MK2 + MK2 MAX MK3 AX12 GX15",
            6599,
            "https://www.olx.ua/test",
        )

    def test_show_card_price_as_reference(self):
        from tests.test_presentation import styled

        msg = monitor.alert(self.rule, self.item, drop=True)
        self.assertTrue(msg.startswith("▫️"))
        self.assertIn("перевір ціну для TX16S в описі", msg)
        self.assertIn("Ціна картки · 6 599 грн", msg)
        self.assertNotIn("у межах бюджету", msg)
        self.assertNotIn("Зниження", msg)
        self.assertIn(("underline", monitor.UNKNOWN), styled(msg))
        self.assertIn(("underline", "Групове оголошення"), styled(msg))
        self.assertNotIn(("bold", "6 599 грн"), styled(msg))
        self.assertTrue(msg.endswith(self.item.url))

    def test_single_and_multi(self):
        for title in (
            "TX16S MK2 / MKIII",
            "TX16S МК2 + МК2 МАХ",
            "TX16S ELRS/4in1",
            "TX16S і GX15",
            "TX16S та Боксер",
            "Пульти TX16S",
            "TX16S різні моделі",
        ):
            self.assertTrue(monitor.group_price(self.rule, title), title)
        for title in (
            "TX16S MKII (MK2) MAX + акумулятор",
            "TX16S MK3 з кейсом",
            "TX16S 4in1 та зовнішній модуль ELRS",
        ):
            self.assertFalse(monitor.group_price(self.rule, title), title)
        self.assertFalse(
            monitor.group_price(
                dict(name="Тримач", any=["тримач"]), "Тримач для TX16S та TX12"
            )
        )
        self.assertTrue(
            monitor.group_price(
                dict(name="Тримач", any=["тримач"]), "Тримач в асортименті"
            )
        )

    def test_no_fake_price_drop(self):
        from dataclasses import replace

        for hosted in (True, False):
            store = monitor.Store(":memory:")
            db = store.db
            self.addCleanup(db.close)
            if hosted:
                sub.setup(db, 1, [self.rule], 1)
                row = db.execute("SELECT id,uid,cfg,preview,rev FROM subs").fetchone()

            def scan(items):
                if hosted:
                    sub.record(db, 1, row, {("olx", "url"): items}, 1)
                else:
                    store.snapshot(self.rule, "url", items)

            scan([])
            scan([self.item])
            scan([replace(self.item, price=5000)])
            self.assertIsNone(db.execute("SELECT price FROM seen").fetchone()[0])
            single = replace(self.item, title="TX16S MK2", price=4500)
            scan([single])
            scan([replace(single, price=4200)])
            query = (
                "SELECT payload FROM deliveries" if hosted else "SELECT text FROM queue"
            )
            messages = [r[0] for r in db.execute(query)]
            self.assertEqual(len(messages), 2)
            self.assertIn("Групове оголошення", messages[0])
            self.assertIn("Зниження", messages[1])
            self.assertIn("4 200", messages[1])
