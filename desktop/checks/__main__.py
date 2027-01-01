"""Offline desktop checks. No live accounts, traffic or user data."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

import sites
from desktop import core, network, runner
from desktop.dialogs import SearchDialog
from desktop.window import Window


def cfg(terms="TX16S", minutes=3):
    return core.criteria(terms, "", "чохол", "8500", ["olx"], minutes)


def listing(price, suffix="a", title="TX16S MK2"):
    return sites.Item(
        "olx/" + suffix,
        title,
        price,
        "https://www.olx.ua/d/uk/obyavlenie/model-ID" + suffix + ".html",
    )


class Local(unittest.TestCase):
    def setUp(self):
        self.db = core.database(":memory:")
        self.addCleanup(self.db.close)
        self.ident = core.save(self.db, cfg())
        self.token, self.pages = next(iter(core.plan(self.db, 0).items()))

    def scan(self, items, now=1):
        return core.apply(self.db, self.token, {self.pages[0]: items}, now)

    def test_baseline_then_new_and_lower(self):
        self.assertEqual(self.scan([listing(9100), listing(200, "b", "чохол TX16S")]), [])
        self.assertEqual(self.scan(None), [])
        self.assertEqual(self.scan([listing(None)]), [])
        found = self.scan([listing(7500), listing(None, "b")])
        self.assertEqual(found, [(listing(7500), 9100), (listing(None, "b"), None)])
        self.assertFalse(self.scan([listing(7500)]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM events").fetchone()[0], 2)

    def test_stale_responses_and_cascade(self):
        self.scan([listing(9100)])
        core.toggle(self.db, self.ident)
        self.assertFalse(core.plan(self.db, 600))
        core.toggle(self.db, self.ident)
        self.assertFalse(self.scan([listing(7000)]))
        core.save(self.db, cfg(minutes=6), self.ident)
        self.assertEqual(self.db.execute("SELECT count(*) FROM listings").fetchone()[0], 1)
        core.save(self.db, cfg("TX12"), self.ident)
        self.assertFalse(self.scan([listing(6000)]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM listings").fetchone()[0], 0)
        self.db.execute("DELETE FROM watches")
        self.assertFalse(self.scan([listing(5000)]))

    def test_reopen_no_replay_after_sleep(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            db = core.database(path)
            core.save(db, cfg())
            core.apply(db, self.token, {self.pages[0]: [listing(7000)]}, 5)
            db.close()
            db = core.database(path)
            try:
                self.assertFalse(core.plan(db, 184))
                self.assertEqual(len(core.plan(db, 100000)), 1)
                self.assertFalse(
                    core.apply(db, self.token, {self.pages[0]: [listing(7000)]}, 100000)
                )
                self.assertFalse(core.plan(db, 100001))
            finally:
                db.close()

    def test_mixed_results(self):
        two = core.criteria("TX16S", "", "", "", ["olx", "prom"], 10)
        db = self.db
        sid = core.save(db, two)
        olx, prom = core.plan(db, 1)[sid, 0]
        offer = sites.Item("prom/p-12", "TX16S", 3000, "https://prom.ua/ua/p-12-test.html")
        self.assertFalse(core.apply(db, (sid, 0), {olx: [listing(8000)], prom: None}, 1))
        self.assertIn(
            "недоступно", db.execute("SELECT status FROM watches WHERE id=?", (sid,)).fetchone()[0]
        )
        self.assertEqual(
            core.apply(db, (sid, 0), {olx: [listing(6000)], prom: [offer]}, 601),
            [(listing(6000), 8000)],
        )

    def test_dedupe_and_pause_in_flight(self):
        from concurrent.futures import Future

        sid = core.save(self.db, cfg())
        work = runner.Runner(self.db)
        future = Future()
        with patch("desktop.runner.background", return_value=future) as call:
            self.assertIsNone(work.tick(0))
            core.toggle(self.db, sid)
            self.assertIsNone(work.tick(1))
            future.set_result([listing(5000)])
            self.assertEqual(work.tick(2), {self.ident: []})
            call.assert_called_once()

    def test_filters_and_safe_links(self):
        for bad in ["", "https://test.com", "one,two,three,four,five,six,seven"]:
            with self.assertRaises(ValueError):
                cfg(bad)
        for source in [[], ["other"], ["prom"]]:
            with self.assertRaises(ValueError):
                core.criteria("test", "", "", "", source, 3)
        for url in ["file:///etc/hosts", "https://www.olx.ua@example.org", "https://www.olx.ua/a"]:
            self.assertFalse(core.valid_link("olx", url))
        with self.assertRaises(ValueError):
            network.fetch("olx", "https://bad.example/")
        self.scan([listing(4000, title="TX16S MK2 MK3")])
        self.assertFalse(self.scan([listing(3000, title="TX16S MK2 MK3")]))

    def test_split_and_escape(self):
        messages = list(
            core.summaries(cfg(), [(listing(8000, str(i), "TX16S <u> &"), 9000) for i in range(65)])
        )
        self.assertGreater(len(messages), 1)
        self.assertTrue(all(len(m) < 4096 and "<u>" not in m for m in messages))
        self.assertEqual(sum(m.count("<a href=") for m in messages), 65)
        self.assertIn("9 000 грн → 8 000 грн", messages[0])

    @patch("desktop.network.telegram")
    def test_private_code(self, api):
        msg = {"message": {"chat": {"type": "group", "id": 1}, "from": {"id": 1}, "text": "code"}}
        api.return_value = [msg]
        with self.assertRaises(ValueError):
            network.pair("fake", "code")
        msg["message"]["chat"]["type"] = "private"
        with self.assertRaises(ValueError):
            network.pair("fake", "other")
        self.assertEqual(network.pair("fake", "code"), 1)
        network.notify(("fake", 1), "text")
        self.assertEqual(api.call_args.args[1], "sendMessage")
        self.assertEqual(api.call_args.args[2]["chat_id"], 1)

    def test_window(self):
        app = QApplication.instance() or QApplication([])
        w = Window(self.db)
        w.timer.stop()
        self.addCleanup(w.close)
        dialog = SearchDialog(w)
        dialog.form.terms.setText("TX16S")
        dialog.form.interval.setValue(3)
        dialog.form.sources["prom"].setChecked(True)
        self.assertEqual(dialog.form.interval.value(), 10)
        dialog.form.submit()
        self.assertEqual(dialog.cfg["sources"], ["olx", "prom"])
        self.scan([listing(9000)])
        self.scan([listing(7000)])
        w.reload()
        w.tabs.setCurrentIndex(1)
        self.assertIn("9 000 грн → 7 000 грн", w.table.item(0, 1).text())
        self.assertIn("(−2 000 грн)", w.table.item(0, 1).toolTip())
        self.assertIn("22.2%", w.table.item(0, 1).toolTip())
        with patch("desktop.results.QDesktopServices.openUrl") as open_url:
            w.open_button.click()
            open_url.assert_called_once()
        w.pause.click()
        self.assertFalse(core.plan(self.db, 900))
        w.close()
        app.processEvents()

    def test_first_search_keyboard_and_theme(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        app = QApplication.instance() or QApplication([])
        db = core.database(":memory:")
        self.addCleanup(db.close)
        w = Window(db)
        self.addCleanup(w.close)
        w.timer.stop()
        w.resize(875, 530)
        w.show()
        app.processEvents()
        form = w.first
        form.terms.setText("https://example.com")
        QTest.keyClick(form.terms, Qt.Key_Return)
        self.assertTrue(form.errors[form.terms].text())
        self.assertIsNone(w.ident)
        form.terms.setText("Кавомолка")
        QTest.keyClick(form.terms, Qt.Key_Return)
        self.assertEqual(form.terms.tokens, ["Кавомолка"])
        self.assertIsNone(w.ident)
        QTest.keyClick(form.terms, Qt.Key_Return)
        app.processEvents()
        self.assertEqual(w.watches.count(), 1)
        self.assertEqual(w.cfg["any"], ["Кавомолка"])
        old = w.dark
        w.set_theme("light" if old else "dark")
        self.assertNotEqual(old, w.dark)
        for action in (w.settings_button, w.pause, w.add, w.copy):
            self.assertTrue(action.accessibleName())
            self.assertFalse(action.icon().isNull())
        self.assertTrue(w.add.isVisible())
        self.assertTrue(
            w.rect().contains(w.open_button.mapTo(w, w.open_button.rect().bottomRight()))
        )

    def test_click_to_phone(self):
        from concurrent.futures import Future

        app = QApplication.instance() or QApplication([])
        w = Window(self.db)
        w.timer.stop()
        self.addCleanup(w.close)
        w.delivery.account = ("fake", 7)

        def complete(fn, *args):
            future = Future()
            future.set_result(fn(*args))
            return future

        with (
            patch("desktop.runner.background", side_effect=complete),
            patch("desktop.network.fetch", side_effect=[[listing(9000)], [listing(6500)]]),
            patch("desktop.network.telegram") as api,
            patch("desktop.window.time", return_value=100) as now,
        ):
            w.tick()
            w.tick()
            api.assert_not_called()
            w.runner.start_after = 0
            now.return_value = 281
            w.tick()
            w.tick()
            api.assert_called_once()
            text = api.call_args.args[2]["text"]
            self.assertIn("9 000 грн → 6 500 грн", text)
            self.assertIn(listing(6500).url, text)
            self.assertNotIn("fake", text)
            w.telegram()
            self.assertIsNone(w.delivery.account)
            self.assertNotIn("fake", " ".join(self.db.iterdump()))
        app.processEvents()

    def test_remove_all_history(self):
        self.scan([listing(9100)])
        self.scan([listing(6100)])
        with self.db:
            self.db.execute("DELETE FROM watches")
        for table in ("listings", "events", "ready"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)


def load_tests(loader, suite, pattern):
    from desktop.checks import (
        beta_checks,
        chat_checks,
        currency_checks,
        privacy_checks,
        refinement_checks,
        workspace_checks,
    )

    suite.addTests(loader.loadTestsFromModule(workspace_checks))
    suite.addTests(loader.loadTestsFromModule(beta_checks))

    suite.addTests(loader.loadTestsFromModule(chat_checks))
    suite.addTests(loader.loadTestsFromModule(currency_checks))
    suite.addTests(loader.loadTestsFromModule(privacy_checks))
    suite.addTests(loader.loadTestsFromModule(refinement_checks))
    return suite


if __name__ == "__main__":
    unittest.main()
