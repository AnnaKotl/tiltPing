"""Search budget, ordering and deletion checks with isolated data."""

import io
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import monitor
import sites
from desktop import core, history, marks, runner
from desktop.ui import Hint
from desktop.window import Window


def offer(price, key="a", title="iPhone 17 Pro 256 GB"):
    return sites.Item(
        "olx/" + key, title, price, f"https://www.olx.ua/d/uk/obyavlenie/example-ID{key}.html"
    )


class DesktopRefinement(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.db = core.database(self.folder / "sample.sqlite3")
        self.addCleanup(self.db.close)
        self.cfg = core.criteria(
            "iPhone 17 Pro, Айфон 17 Про, iphone17pro, Apple 17 Pro",
            "256 GB, 256 ГБ",
            "чохол, case",
            "32000",
            ["olx"],
            15,
            minimum_price="24000",
            strict_budget=True,
        )
        self.ident = core.save(self.db, self.cfg)

    def apply(self, *items, stamp=1):
        token, pages = next(iter(core.plan(self.db, stamp).items()))
        return core.apply(self.db, token, {pages[0]: items}, stamp)

    def test_aliases_budget_and_export(self):
        self.assertTrue(monitor.matches(self.cfg, "IPHONE17-PRO 256gb"))
        self.assertFalse(monitor.matches(self.cfg, "iPhone 17 Pro case 256 GB"))
        self.assertTrue(monitor.matches(self.cfg, "apple 17 pro 256 ГБ"))
        requests = next(iter(core.plan(self.db, 1).values()))
        self.assertEqual(len(requests), 2)
        self.assertFalse(self.apply(offer(34000), offer(2000, "b"), offer(None, "c")))
        self.assertFalse(list(history.rows(self.db, self.ident, False, cfg=self.cfg)))
        self.assertEqual(
            self.apply(offer(31000), offer(1999, "b"), stamp=901), [(offer(31000), 34000)]
        )
        rows = list(history.rows(self.db, self.ident, False, cfg=self.cfg))
        self.assertEqual([row["price"] for row in rows], [31000])
        output = io.StringIO()
        history.export_csv(output, self.db, self.ident, False, cfg=self.cfg)
        self.assertIn("31000", output.getvalue())
        self.assertNotIn("1999", output.getvalue())

    def test_sort_filter_and_group_price(self):
        self.apply(
            offer(31000, "a"),
            offer(30000, "b"),
            offer(None, "c"),
            offer(26000, "d", "iPhone 17 Pro 256 GB в асортименті"),
        )
        marks.toggle(self.db, self.ident, "olx/a", "favorite")
        rows = history.rows(self.db, self.ident, False, 2, sort="price", cfg=self.cfg)
        self.assertEqual([row["key"] for row in rows], ["olx/b", "olx/a"])
        rows = history.rows(
            self.db,
            self.ident,
            False,
            source="olx",
            favorites=True,
            sort="price",
            descending=True,
            cfg=self.cfg,
        )
        self.assertEqual([r["key"] for r in rows], ["olx/a"])
        rows = history.rows(self.db, self.ident, False, price_filter="unknown")
        self.assertEqual({r["key"] for r in rows}, {"olx/c", "olx/d"})

    def test_category_checks_stay_open_and_apply_to_results_and_export(self):
        app = QApplication.instance() or QApplication([])
        self.apply(*(offer(30000 + i, str(i)) for i in range(4)))
        for key, flag in (("0", "favorite"), ("1", "closed"), ("2", "favorite"), ("2", "closed")):
            marks.toggle(self.db, self.ident, f"olx/{key}", flag)
        window = Window(self.db)
        self.addCleanup(window.close)
        window.timer.stop()
        window.show()
        pick = window.filter
        menu = pick.menu_widget
        menu.popup(pick.mapToGlobal(pick.rect().bottomLeft()))
        app.processEvents()
        QTest.mouseClick(
            menu, Qt.LeftButton, pos=menu.actionGeometry(pick.options["favorite"]).center()
        )
        self.assertTrue(menu.isVisible())
        self.assertEqual(pick.categories, ("favorite",))
        menu.setActiveAction(pick.options["closed"])
        QTest.keyClick(menu, Qt.Key_Space)
        self.assertTrue(menu.isVisible())
        self.assertEqual(pick.categories, ("favorite", "closed"))
        self.assertEqual(window.table.rowCount(), 3)
        output = io.StringIO()
        history.export_csv(output, self.db, self.ident, False, **window.view_options())
        self.assertEqual(len(output.getvalue().splitlines()), 4)
        self.assertNotIn("30003", output.getvalue())
        QTest.keyClick(menu, Qt.Key_Escape)
        self.assertFalse(menu.isVisible())
        window.change_language("en")
        self.assertEqual(window.filter.categories, ("favorite", "closed"))
        window.filter.options["all"].trigger()
        self.assertEqual(window.filter.categories, ("all",))
        self.assertEqual(window.table.rowCount(), 4)
        window.filter.options["closed"].trigger()
        window.filter.options["closed"].trigger()
        self.assertEqual(window.filter.categories, ("active",))

    def test_clear_results_and_drop_pending(self):
        self.apply(offer(31000))
        self.apply(offer(30000), stamp=901)
        marks.toggle(self.db, self.ident, "olx/a", "favorite")
        work = runner.Runner(self.db)
        pending = Future()
        other = Future()
        with patch("desktop.runner.background", side_effect=[pending, other]) as fetch:
            work.tick(1801)
            core.clear_data(self.db)
            work.clear()
            pending.set_result([offer(25000)])
            work.start_after = 0
            work.tick(1802)
            self.assertEqual(fetch.call_count, 2)
            self.assertFalse(work.pages)
        self.assertFalse(list(history.rows(self.db, self.ident, False)))
        self.assertEqual(
            len(list(history.rows(self.db, self.ident, True, filter_by="favorite"))), 1
        )
        self.assertFalse(self.apply(offer(25000), stamp=1803))

    def test_full_reset_removes_settings_and_requires_confirmation(self):
        app = QApplication.instance() or QApplication([])
        prefs = QSettings(str(self.folder / "appearance.ini"), QSettings.IniFormat)
        prefs.setValue("language", "en")
        prefs.setValue("dark", True)
        window = Window(self.db, prefs)
        self.addCleanup(window.close)
        window.timer.stop()
        self.apply(offer(31000))
        (self.folder / "backup.csv").touch()
        with patch("desktop.window.confirm", return_value=False):
            self.assertFalse(window.clear_local(True))
        self.assertEqual(window.watches.count(), 1)
        with patch("desktop.window.confirm", return_value=True):
            self.assertTrue(window.clear_local(True))
        window.timer.stop()
        self.assertEqual(window.watches.count(), 0)
        self.assertEqual(window.theme_mode, "system")
        self.assertEqual(prefs.allKeys(), [])
        self.assertIsNone(window.delivery.account)
        reopened = core.database(self.folder / "sample.sqlite3")
        self.addCleanup(reopened.close)
        for table in ("watches", "listings", "events", "marks", "ready"):
            self.assertFalse(reopened.execute(f"SELECT 1 FROM {table}").fetchone())
        self.assertTrue((self.folder / "backup.csv").exists())
        app.processEvents()

    def test_duplicate_search_copies_only_rules(self):
        app = QApplication.instance() or QApplication([])
        window = Window(self.db)
        self.addCleanup(window.close)
        window.timer.stop()
        self.apply(offer(31000))
        with patch("desktop.window.SearchDialog") as dialog:
            dialog.return_value.exec.return_value = True
            dialog.return_value.cfg = self.cfg.copy()
            window.copy_search()
            dialog.assert_called_once_with(window, self.cfg, copying=True)
        self.assertEqual(window.watches.count(), 2)
        self.assertNotEqual(window.ident, self.ident)
        self.assertTrue(window.cfg["name"].endswith("Копія"))
        self.assertEqual(window.cfg["minimum_uah"], 24000)
        self.assertTrue(list(history.rows(self.db, self.ident, False)))
        self.assertFalse(list(history.rows(self.db, window.ident, False)))
        app.processEvents()

    def test_action_hints_are_inside_window_and_clear_on_leave(self):
        app = QApplication.instance() or QApplication([])
        window = Window(self.db)
        self.addCleanup(window.close)
        window.timer.stop()
        window.resize(875, 530)
        window.show()
        app.processEvents()

        for action, below in ((window.refresh, True), (window.settings_button, False)):
            point = QPointF(action.rect().center())
            QApplication.sendEvent(action, QEnterEvent(point, point, point))
            hint = window.findChild(Hint)
            self.assertTrue(hint.isVisible())
            self.assertEqual(hint.text(), action.toolTip())
            anchor = QRect(action.mapTo(window, action.rect().topLeft()), action.size())
            self.assertTrue(window.rect().contains(hint.geometry()))
            self.assertFalse(hint.geometry().intersects(anchor))
            if below:
                self.assertGreater(hint.y(), anchor.bottom())
            else:
                self.assertLess(hint.geometry().bottom(), anchor.y())
            QApplication.sendEvent(action, QEvent(QEvent.Leave))
            self.assertFalse(hint.isVisible())

    def test_listing_hint_waits_and_cancels_when_pointer_leaves(self):
        app = QApplication.instance() or QApplication([])
        title = "iPhone 17 Pro 256 GB · " + "оголошення з довгою назвою " * 6
        self.apply(offer(31000, title=title.rstrip()))
        window = Window(self.db)
        self.addCleanup(window.close)
        window.timer.stop()
        window.show()
        window.activateWindow()
        app.processEvents()
        table = window.table
        viewport = table.viewport()
        rect = table.visualItemRect(table.item(0, 0))
        point = QPointF(rect.center())
        hover = QMouseEvent(QEvent.MouseMove, point, point, Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        table.hint_timer.setInterval(35)

        QApplication.sendEvent(viewport, hover)
        self.assertTrue(table.hint_timer.isActive())
        QApplication.sendEvent(viewport, QEvent(QEvent.Leave))
        self.assertFalse(table.hint_timer.isActive())

        QApplication.sendEvent(viewport, hover)
        hint = window.findChild(Hint)
        self.assertFalse(hint and hint.isVisible())
        QTest.qWait(100)
        hint = window.findChild(Hint)
        self.assertTrue(hint.isVisible())
        self.assertEqual(hint.text(), title.rstrip())
        table_area = QRect(viewport.mapTo(window, viewport.rect().topLeft()), viewport.size())
        self.assertTrue(table_area.contains(hint.geometry()))
        table.clear_cell_hint()
        self.assertFalse(hint.isVisible())
