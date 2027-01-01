"""Synthetic end-to-end scenarios for Desktop beta, without network or OS alerts."""

from concurrent.futures import Future
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from desktop import activity, backup, core, history, marks, updates, telegram_scan
from desktop.background import Tray
from desktop.checks.refinement_checks import offer
from desktop.listing import timeline
from desktop.results import title_lines
from desktop.window import Window


class Beta(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.db = core.database(self.path / "sample.db")
        self.addCleanup(self.db.close)
        self.cfg = core.criteria(
            "iPhone 17 Pro, Айфон 17 Про",
            "256",
            "Pro Max, Про Макс, чохол для, скло для, на запчастини",
            "40000",
            ["olx"],
            15,
        )
        self.ident = core.save(self.db, self.cfg)
        self.token, self.pages = next(iter(core.plan(self.db, 0).items()))
        self.settings = QSettings(str(self.path / "preferences.ini"), QSettings.IniFormat)

    def scan(self, items, now=100):
        return core.apply(self.db, self.token, dict.fromkeys(self.pages, items), now)

    def window(self):
        w = Window(self.db, self.settings)
        w.timer.stop()
        self.addCleanup(w.close)
        return w

    def test_phone_phrases(self):
        items = [
            offer(33000, str(i), title)
            for i, title in enumerate(
                (
                    "Apple iPhone 17 Pro 256GB + чохол",
                    "Айфон 17 Про 256 ГБ",
                    "Скло для iPhone 17 Pro 256 GB",
                    "iPhone 17 Pro Max 256",
                    "Новий iPhone 17 Pro 512",
                )
            )
        ]
        self.assertFalse(self.scan(items))
        self.assertEqual(
            {row["key"] for row in history.rows(self.db, self.ident, False)}, {"olx/0", "olx/1"}
        )

    def test_tags_and_planned_source(self):
        form = self.window().first
        form.terms.setText("camera, Camera, lens")
        QTest.keyClick(form.terms, Qt.Key_Return)
        self.assertEqual(form.terms.tokens, ["camera", "lens"])
        QTest.keyClick(form.terms, Qt.Key_Backspace)
        self.assertEqual(form.terms.tokens, ["camera"])
        form.rozetka.click()
        self.assertFalse(form.rozetka.isEnabled())
        self.assertFalse(form.rozetka.isChecked())
        self.assertNotIn("rozetka", form.sources)

    def test_listing_title_wraps_without_changing_the_underlying_title(self):
        title = "iPhone 17 Pro 256 GB"
        self.scan([offer(31000, title=title)])
        w = self.window()
        metrics = w.table.fontMetrics()
        width = metrics.horizontalAdvance("iPhone 17 Pro")
        self.assertEqual(title_lines(title, metrics, width), ("iPhone 17 Pro", "256 GB"))
        self.assertEqual(title_lines(title, metrics, width * 3), (title, ""))
        first, second = title_lines(title * 5, metrics, width)
        self.assertTrue(second.endswith("…"))
        self.assertTrue(all(metrics.horizontalAdvance(s) <= width for s in (first, second)))
        self.assertEqual(w.table.item(0, 0).toolTip(), title)

    def test_source_times_combine_only_when_equal(self):
        cfg = dict(self.cfg, sources=["olx", "prom"])
        core.save(self.db, cfg, self.ident)
        token, pages = next(iter(core.plan(self.db, 0).items()))
        core.apply(self.db, token, dict.fromkeys(pages, []), 100)
        w = self.window()
        self.assertIn("OLX + Prom", w.subtitle.text())
        with self.db:
            self.db.execute("UPDATE checks SET success=500 WHERE site='prom'")
        w.reload()
        self.assertNotIn("OLX + Prom", w.subtitle.text())
        self.assertIn("Prom", w.subtitle.text())

    def test_dot_and_history_survive_restart(self):
        self.scan([offer(41000)])
        self.assertFalse(list(history.rows(self.db, self.ident, False, filter_by="unread")))
        self.scan([offer(None)], 105)
        self.scan([offer(36000)], 110)
        reopened = core.database(self.path / "sample.db")
        self.addCleanup(reopened.close)
        observation, latest, prices = timeline(reopened, self.ident, "olx/a")
        self.assertEqual(prices, [(110, 36000, 41000, "UAH"), (100, 41000, None, "UAH")])
        self.assertEqual(observation["first_seen"], 100)
        self.assertEqual(latest["seen"], 110)
        self.assertTrue(observation["unread"])
        w = self.window()
        w.render()
        self.assertEqual(w.watches.item(0).data(Qt.UserRole + 7), 1)
        w.read_selected()
        self.assertFalse(list(history.rows(self.db, self.ident, False, filter_by="unread")))

    def test_alerts_distinct_from_display(self):
        self.cfg.update(notify={"new": False, "drop": False, "enter": True, "within": True})
        core.save(self.db, self.cfg, self.ident)
        self.token = (self.ident, 1)
        self.scan([offer(48000)])
        self.assertEqual(len(list(history.rows(self.db, self.ident, False, cfg=self.cfg))), 1)
        self.assertFalse(self.scan([offer(44000)]))
        self.assertEqual(self.scan([offer(38000)]), [(offer(38000), 44000)])
        self.assertFalse(self.scan([offer(37000)]))

    def test_local_filter_and_undo(self):
        self.scan([offer(30000, str(i), "iPhone 17 Pro 256 GB " + str(i)) for i in range(130)])
        w = self.window()
        w.query.setText("GB 112")
        self.assertEqual(w.table.rowCount(), 1)
        self.assertEqual(w.table.key(), "olx/112")
        w.mark("watching")
        w.mark("ignored")
        self.assertEqual(w.table.rowCount(), 0)
        w.undo_mark()
        self.assertEqual(w.table.key(), "olx/112")
        self.assertTrue(w.flags["watching"].isChecked())
        second = core.save(self.db, self.cfg)
        w.reload()
        w.watches.setCurrentRow(1)
        self.assertEqual(w.ident, second)
        self.assertEqual(w.query.text(), "")
        w.watches.setCurrentRow(0)
        self.assertEqual(w.query.text(), "GB 112")
        w.reset_filters()
        self.assertEqual(w.table.rowCount(), 100)

    def test_history_and_telegram_cleanup(self):
        token = "b" * 64
        peer = Mock(token=token, title="test")
        cfg = dict(self.cfg, chats=[token])
        post = replace(offer(33000), key="tg/" + token + "/1", url="")
        telegram_scan.record(self.db, self.ident, cfg, peer, [post], 100)
        self.assertTrue(timeline(self.db, self.ident, post.key)[0])
        telegram_scan.forget(self.db)
        self.assertFalse(timeline(self.db, self.ident, post.key)[0])
        self.assertNotIn(token.encode(), (self.path / "sample.db").read_bytes())

    def test_cancel_in_flight_and_failure(self):
        self.scan([offer(37000)])
        self.scan(None, 101)
        self.assertEqual(
            tuple(self.db.execute("SELECT success,attempt FROM checks").fetchone()), (100, 101)
        )
        w = self.window()
        pending = Future()
        with patch("desktop.runner.background", return_value=pending) as request:
            w.check_now()
            w.check_now()
            w.tick()
            self.assertFalse(w.refresh.isEnabled())
            w.cancel_scan()
            pending.set_result([offer(100)])
            w.tick()
            request.assert_called_once()
        self.assertEqual(self.db.execute("SELECT price FROM listings").fetchone()[0], 37000)

    def test_import_private_and_paused(self):
        core.save(self.db, dict(self.cfg, chats=["b" * 64], chat_alerts=True), self.ident)
        payload = backup.encode(self.db)
        self.assertNotIn(b"bbbbbbbb", payload)
        cfg = backup.decode(payload)[0]
        self.assertNotIn("chats", cfg)
        invalid = json.loads(payload)
        invalid["searches"][0]["session"] = "synthetic"
        with self.assertRaises(ValueError):
            backup.decode(json.dumps(invalid).encode())
        path = self.path / "rules.json"
        path.write_bytes(payload)
        with (
            patch("desktop.backup.QFileDialog.getOpenFileName", return_value=(str(path), "")),
            patch("desktop.window.confirm", return_value=True),
        ):
            backup.restore(self.window())
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT active FROM watches ORDER BY id")], [1, 0]
        )

    def test_update_lookup_and_tray_privacy(self):
        self.assertGreater(updates.version("v0.10.0"), updates.version("v0.9.9"))
        self.assertFalse(updates.version("v0.9.9/other"))
        with patch("desktop.updates.http.client.HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"tag_name":"v0.9.0","body":"Fix","assets":[]}'
            self.assertEqual(updates.latest(), ("v0.9.0", "Fix", False))
        tray = Mock(window=self.window())
        Tray.notify(tray, 1, [(offer(34000), 41000)])
        self.assertNotIn("iPhone", str(tray.showMessage.call_args))
        self.assertEqual(tray.destination, (1, "olx/a"))

    def test_read_all_and_cascade(self):
        self.scan([])
        self.scan([offer(36000)])
        activity.read(self.db, self.ident)
        self.assertEqual(self.db.execute("SELECT unread FROM observations").fetchone()[0], 0)
        marks.toggle(self.db, self.ident, "olx/a", "muted")
        self.scan([offer(26000)])
        self.assertEqual(self.db.execute("SELECT unread FROM observations").fetchone()[0], 0)
        core.clear_data(self.db, reset=True)
        for table in ("checks", "observations", "tg_observations"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
