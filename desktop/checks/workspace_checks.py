"""Offline regression tests for desktop review, local history and actions."""

import ast
import csv
import io
import tempfile
import unittest
from pathlib import Path
from string import Formatter
from unittest.mock import Mock, patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from desktop import core, history, i18n, marks, preferences, telegram_scan
from desktop.checks.chat_checks import CATALOG, SOURCE, TOKEN
from desktop.checks.chat_checks import listing as post
from desktop.window import Window
from sites import Item


def offer(key, amount, title="Camera XT"):
    return Item(
        "olx/" + key, title, amount, "https://www.olx.ua/d/uk/obyavlenie/camera-ID" + key + ".html"
    )


class Workspace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(i18n.set_language, "uk")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.db = core.database(self.folder / "test.db")
        self.addCleanup(self.db.close)
        self.cfg = core.criteria("Camera, TX16S", "", "", "8900", ["olx"], 5, [TOKEN])
        self.ident = core.save(self.db, self.cfg)
        self.token, self.pages = next(iter(core.plan(self.db, 0).items()))
        self.ts = 0

    def scan(self, *items):
        self.ts += 300
        return core.apply(self.db, self.token, {self.pages[0]: items}, self.ts)

    def window(self):
        win = Window(self.db, QSettings(str(self.folder / "appearance.ini"), QSettings.IniFormat))
        win.timer.stop()
        self.addCleanup(win.close)
        return win

    def rows(self, kind, changes=False):
        return list(history.rows(self.db, self.ident, changes, filter_by=kind))

    def test_events_and_last_change(self):
        self.scan(offer("A", 9000))
        self.scan(offer("A", None))
        self.assertEqual(self.scan(offer("A", 9100)), [])
        self.assertEqual(self.rows("up")[0]["previous"], 9000)
        self.assertEqual(self.scan(offer("A", 8000)), [(offer("A", 8000), 9100)])
        self.scan(offer("A", 8000))
        self.assertEqual(self.rows("up"), [])
        self.assertEqual(self.rows("up", True)[0]["price"], 9100)
        self.assertEqual(self.rows("down")[0]["previous"], 9100)
        self.scan(offer("B", None), offer("C", 10, "Camera starting at 10"))
        self.scan(offer("C", 20, "Camera starting at 10"))
        self.assertEqual(len(self.rows("up", True)), 1)
        self.assertIn("8 000", history.analysis(self.db, self.ident, self.cfg))

    def test_repeat_mute_scopes_and_undo(self):
        self.scan(offer("A", 3000))
        self.assertTrue(self.scan(offer("B", 3000, " CAMERA   xt ")))
        self.assertEqual([r["key"] for r in self.rows("repeat")], ["olx/B"])
        marks.toggle(self.db, self.ident, "olx/B", "muted")
        self.assertEqual(self.scan(offer("C", 3000), offer("A", 2900)), [])
        self.assertEqual(len(self.rows("muted")), 3)
        self.assertEqual(self.rows("active"), [])
        self.assertTrue(self.scan(offer("D", 3100, "Camera XT pro")))
        self.assertEqual(len(self.rows("active")), 1)
        marks.toggle(self.db, self.ident, "olx/C", "muted")
        self.assertTrue(self.scan(offer("A", 2800)))
        self.assertFalse(self.rows("muted"))
        self.assertEqual(len(self.rows("active")), 4)

    def test_marked_chat_never_reaches_disk_or_csv(self):
        record = telegram_scan.record
        record(self.db, 1, self.cfg, SOURCE, [post(8100)], 1)
        key = post(8100).key
        for flag in ("favorite", "muted"):
            marks.toggle(self.db, 1, key, flag)
        self.assertFalse(record(self.db, 1, self.cfg, SOURCE, [post(8000, 2)], 2))
        self.assertEqual(len(self.rows("muted")), 2)
        self.assertTrue(self.rows("favorite"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM marks").fetchone()[0], 0)
        for changes in (True, False):
            output = io.StringIO()
            history.export_csv(output, self.db, 1, changes)
            self.assertEqual(len(list(csv.reader(io.StringIO(output.getvalue())))), 1)
        self.assertNotIn(b"hidden-seller", (self.folder / "test.db").read_bytes())
        self.assertNotIn(key.encode(), (self.folder / "test.db").read_bytes())
        telegram_scan.forget(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_marks").fetchone()[0], 0)

    def test_buttons_reopen_and_delete(self):
        self.scan(offer("A", 8000), offer("B", 8500, "Camera II"))
        win = self.window()
        win.table.select_key("olx/A")
        for flag in ("favorite", "watching", "contact"):
            win.flags[flag].click()
            self.assertTrue(win.flags[flag].isChecked())
        self.assertEqual(win.table.currentRow(), 0)
        win.flags["closed"].click()
        self.assertEqual(win.table.rowCount(), 1)
        self.assertFalse(self.scan(offer("A", 7500)))
        win.filter.set_categories(("closed",))
        self.assertEqual(win.table.key(), "olx/A")
        win.flags["closed"].click()
        self.assertTrue(self.scan(offer("A", 7400)))
        win.close()
        db = core.database(self.folder / "test.db")
        try:
            self.assertEqual(history.rows(db, 1, False, filter_by="favorite").fetchone()["key"], "olx/A")
            db.execute("DELETE FROM watches")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM marks").fetchone()[0], 0)
        finally:
            db.close()

    def test_csv_and_share(self):
        self.scan(*(offer(str(i), 4000, "  =Camera, +1") for i in range(110)))
        win = self.window()
        self.assertEqual(win.table.rowCount(), 100)
        dest = self.folder / "results.csv"
        with patch("desktop.window.QFileDialog.getSaveFileName", return_value=(str(dest), "")):
            win.export()
        data = list(csv.reader(io.StringIO(dest.read_text(encoding="utf-8-sig"))))
        self.assertEqual(len(data), 111)
        self.assertTrue(data[0][4].endswith("(UTC)"))
        self.assertEqual(data[1][4], "1970-01-01T00:05:00+00:00")
        self.assertEqual(data[1][0], "'=Camera, +1")
        for prefix in ("+", "-", "@", "="):
            self.assertEqual(history.safe_title("\t" + prefix + "test"), "'" + prefix + "test")
        with patch("desktop.preferences.QApplication.clipboard") as clipboard:
            win.share_button.click()
            clipboard.return_value.setText.assert_called_once_with(preferences.REPO)

    def test_language_change_preserves_session_and_labels(self):
        self.scan(offer("A", 8000))
        self.scan(offer("A", 8500))
        win = self.window()
        win.chats = telegram_scan.ChatScan(self.db, Mock(), CATALOG)
        win.delivery.account = ("synthetic", 123)
        win.analyze.click()
        win.flags["favorite"].click()
        win.filter.set_categories(("favorite",))
        win.tabs.setCurrentIndex(1)
        win.change_language("en")
        self.assertEqual(win.filter.accessibleDescription(), "Favorites")
        self.assertEqual(win.table.key(), "olx/A")
        self.assertEqual(win.tabs.currentIndex(), 1)
        self.assertTrue(win.analyze.isChecked())
        self.assertTrue(win.same_account())
        self.assertIn("Median", win.summary.text())
        self.assertIn("Open on OLX", next(core.summaries(self.cfg, [(offer("A", 6000), 8000)])))
        self.assertIn("New", next(telegram_scan.phone_messages([(8000, None, "")])))
        self.assertEqual(self.window().tabs.tabText(0).split()[0], "Matches")

    def test_draft_and_minimum_size(self):
        self.db.execute("DELETE FROM watches")
        win = self.window()
        win.resize(875, 530)
        win.show()
        win.first.advanced.click()
        win.first.terms.setText("Camera")
        win.first.exclude.setText("lens")
        win.first.sources["prom"].setChecked(True)
        draft = win.first.draft()
        for lang in ("en", "uk"):
            win.change_language(lang)
            win.change_theme()
            self.app.processEvents()
            self.assertEqual(draft, win.first.draft())
            self.assertGreaterEqual(win.first.interval.height(), 34)
            self.assertGreaterEqual(win.first.budget.height(), 34)
            self.assertTrue(win.first.budget.isEnabled())

    def test_legacy_search_and_orphan_event(self):
        self.scan(offer("A", 8000))
        self.scan(offer("B", 7900))
        with self.db:
            self.db.execute("DELETE FROM listings WHERE key='olx/B'")
            self.db.execute("DROP TABLE marks")
        reopened = core.database(self.folder / "test.db")
        try:
            marks.toggle(reopened, 1, "olx/B", "favorite")
            self.assertEqual(
                history.rows(reopened, 1, True, filter_by="favorite").fetchone()["key"], "olx/B"
            )
            self.assertEqual(history.rows(reopened, 1, False).fetchone()["price"], 8000)
            self.assertEqual(reopened.execute("SELECT count(*) FROM marks").fetchone()[0], 2)
        finally:
            reopened.close()

    def test_same_title_in_other_chat_and_watch(self):
        self.scan(offer("A", 8800))
        marks.toggle(self.db, 1, "olx/A", "muted")
        other = core.save(self.db, self.cfg)
        core.apply(self.db, (other, 0), {self.pages[0]: []}, 300)
        self.assertTrue(core.apply(self.db, (other, 0), {self.pages[0]: [offer("A", 8800)]}, 600))
        telegram_scan.record(self.db, 1, self.cfg, SOURCE, [], 300)
        self.assertTrue(
            telegram_scan.record(
                self.db, 1, self.cfg, SOURCE, [Item(f"tg/{TOKEN}/10", "Camera XT", 8800, "")], 600
            )
        )

    def test_welcome_timeline_and_manual_navigation(self):
        from desktop.welcome import Welcome

        dialog = Welcome(None)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.position, 0)
        self.assertTrue(dialog.steps[0].isChecked())
        if not dialog.timer.isActive():
            dialog.steps[1].click()
            self.assertEqual(dialog.position, 1)
            return
        for index in (1, 2):
            dialog.timer.timeout.emit()
            dialog.motion.setCurrentTime(dialog.motion.duration() // 2)
            self.assertAlmostEqual(dialog.position, index - 0.5)
            dialog.motion.setCurrentTime(dialog.motion.duration())
            self.assertEqual(dialog.position, index)
        self.assertFalse(dialog.timer.isActive())
        dialog.timer.timeout.emit()
        self.assertEqual(dialog.position, 2)
        dialog.steps[1].click()
        self.assertFalse(dialog.timer.isActive())
        self.assertEqual(dialog.position, 1)
        self.assertEqual([b.isChecked() for b in dialog.steps], [False, True, False])

    def test_price_delta(self):
        self.assertEqual(core.price_delta(42000, 39000), "(−3 000 грн)")
        self.assertEqual(core.price_delta(39000, 42000), "(+3 000 грн)")
        for before, after in ((None, 100), (100, None), (100, 100)):
            self.assertEqual(core.price_delta(before, after), "")
        i18n.set_language("en")
        self.assertEqual(core.price_delta(42000, 39000), "(−3 000 UAH)")

    def test_catalog(self):
        for lang, catalog in i18n.CATALOGS.items():
            if lang == "uk":
                continue
            for path in Path(__file__).resolve().parents[1].glob("*.py"):
                for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "t":
                        for node in ast.walk(call.args[0]):
                            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                                self.assertIn(node.value, catalog)

            def fields(fmt):
                return {name for _, name, _, _ in Formatter().parse(fmt) if name}

            for key, val in catalog.items():
                self.assertEqual(fields(key), fields(val))

    def test_check_now_on_pause_and_stale_revision(self):
        from concurrent.futures import Future

        from desktop.checks.chat_checks import OTHER, listing

        self.scan(offer("A", 8000))
        mixed = core.criteria("Camera, TX16S", "", "", "8900", ["olx"], 5, [TOKEN, OTHER])
        core.save(self.db, mixed, 1)
        core.toggle(self.db, 1)
        w = self.window()
        reader = Mock()
        w.chats = telegram_scan.ChatScan(self.db, reader, CATALOG)
        results = Future()
        reply = Future()
        reply.set_result([listing(7100)])
        reader.submit.return_value = reply
        with (
            patch("desktop.runner.background", return_value=results) as web,
            patch("desktop.window.time", return_value=333),
        ):
            w.refresh.click()
            self.assertFalse(w.refresh.isEnabled())
            w.tick()
            w.check_now()
            self.assertEqual(web.call_count, 1)
            results.set_result([offer("A", 7000)])
            w.runner.start_after = 0
            w.chats.next_request = 0
            w.tick()
            self.assertFalse(w.refresh.isEnabled())
            w.tick()
            w.tick()
            self.assertEqual(web.call_count, len(self.pages))
            self.assertEqual(reader.submit.call_count, 2)
            self.assertTrue(w.refresh.isEnabled())
            self.assertEqual(self.rows("down")[0]["previous"], 8000)
            self.assertFalse(self.db.execute("SELECT active FROM watches").fetchone()[0])
            self.assertFalse(core.plan(self.db, 9999999))
            self.assertFalse(w.chats.manual)
            self.assertFalse(w.runner.manual)
            pending = Future()
            web.return_value = pending
            w.runner.start_after = 0
            w.refresh.click()
            w.tick()
            w.pause.click()
            pending.set_result([offer("A", 2000)])
            w.tick()
            self.assertEqual(self.rows("down")[0]["price"], 7000)

    def test_refresh_before_due_resets_interval(self):
        from concurrent.futures import Future

        self.scan(offer("A", 8000))
        w = self.window()
        response = Future()
        response.set_result([offer("A", 7650)])
        with (
            patch("desktop.runner.background", return_value=response) as fetch,
            patch("desktop.window.time", return_value=333),
        ):
            w.tick()
            fetch.assert_not_called()
            w.refresh.click()
            w.tick()
            for _ in self.pages:
                w.runner.start_after = 0
                w.tick()
            self.assertTrue(w.refresh.isEnabled())
            self.assertEqual(fetch.call_count, len(self.pages))
            self.assertCountEqual([call.args[1:] for call in fetch.call_args_list], self.pages)
            self.assertFalse(core.plan(self.db, 632))
            self.assertIn(self.token, core.plan(self.db, 633))
            self.assertEqual(self.rows("down")[0]["price"], 7650)

    def test_refresh_chat_only_needs_login(self):
        core.save(self.db, core.criteria("camera", "", "", "", [], 5, [TOKEN]), 1)
        w = self.window()
        self.assertFalse(w.refresh.isEnabled())
        w.check_now()
        self.assertFalse(w.runner.manual)
        w.chats = telegram_scan.ChatScan(self.db, Mock(), CATALOG)
        w.chat_info()
        self.assertTrue(w.refresh.isEnabled())
        w.refresh.click()
        self.assertTrue(w.chats.manual)
        self.assertFalse(w.runner.manual)

    def test_product_search_examples(self):
        examples = [
            (
                "iPhone 16 Pro",
                "256 GB, 256 ГБ",
                "Pro Max, чохол, case",
                "Apple iPhone 16 Pro 256ГБ",
                "iPhone 16 Pro Max 256 GB",
                "iPhone 16 Pro 128 GB",
            ),
            (
                "MacBook Pro",
                "M1 Pro",
                "запчастини, for parts",
                "MacBook Pro 14 M1 Pro",
                "MacBook Pro M1 Pro for parts",
                "MacBook Pro M2",
            ),
            (
                "Nike Vomero 5",
                "EU 39, 39 розмір",
                "репліка, replica",
                "Nike Vomero 5 EU39",
                "Nike Vomero 5 39 розмір репліка",
                "Nike Vomero 5 EU 40",
            ),
            (
                "TX16S",
                "MK3, MK III",
                "чохол, ремкомплект",
                "RadioMaster TX 16 S MK III",
                "Чохол TX16S MK3",
                "TX16S MK2",
            ),
        ]
        for name, terms, excluded, match, skip, wrong in examples:
            with self.subTest(name=name):
                cfg = core.criteria(name, terms, excluded, "", ["olx", "prom"], 15)
                ident = core.save(self.db, cfg)
                token = (ident, 0)
                pages = core.plan(self.db, 0)[token]
                self.assertEqual({site for site, _ in pages}, {"olx", "prom"})
                items = [offer(str(i), 5000, title) for i, title in enumerate((match, skip, wrong))]
                core.apply(self.db, token, {next(p for p in pages if p[0] == "olx"): items}, 10)
                self.assertEqual([row["title"] for row in history.rows(self.db, ident, False)], [match])
