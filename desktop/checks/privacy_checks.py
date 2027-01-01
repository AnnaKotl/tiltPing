"""Desktop data-flow tests with synthetic messages and local transport doubles."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication

from desktop import core, network
from desktop import telegram_scan as scan
from desktop.chat_dialogs import Login
from desktop.checks.chat_checks import (
    CATALOG,
    LINK,
    OTHER,
    SOURCE,
    TOKEN,
    completed,
    listing,
    rule,
)
from desktop.window import Window


def inline(fn, *args):
    return completed(fn(*args))


class Privacy(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "searches.sqlite3"
        self.db = core.database(self.path)
        self.addCleanup(self.db.close)
        self.window = Window(self.db)
        self.window.timer.stop()
        self.addCleanup(self.window.close)

    def test_mixed_search_runs_with_no_user_keys(self):
        w = self.window
        cfg = core.criteria("TX16S", "ELRS", "чохол", "8500", ["olx", "prom"], 10, [TOKEN], True)
        core.save(self.db, cfg)
        w.reload()
        targets = []
        requests = []

        def endpoint(host, **options):
            targets.append(host)
            conn = Mock()
            conn.request.side_effect = lambda method, path, headers: requests.append((method, path))
            response = conn.getresponse.return_value
            response.status = 200
            response.read1.side_effect = [b"html", b""]
            return conn

        with (
            patch("desktop.network.http.client.HTTPSConnection", side_effect=endpoint),
            patch("desktop.network.sites.parse", return_value=[]),
            patch("desktop.runner.background", side_effect=inline),
            patch("desktop.telegram_reader.TelegramClient") as client,
            patch("desktop.network.telegram") as bot,
        ):
            for _ in range(3):
                w.runner.start_after = 0
                w.tick()
            client.assert_not_called()
            bot.assert_not_called()
        self.assertCountEqual(targets, ["www.olx.ua", "prom.ua"])
        for verb, path in requests:
            self.assertEqual(verb, "GET")
            self.assertIn("tx16s", path)
            for secret in (TOKEN, "8500", "elrs", "чохол"):
                self.assertNotIn(secret, path.lower())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ready").fetchone()[0], 2)
        self.assertIn("Увійди", w.chat_status.text())

    def test_bot_pair_and_marketplace_delivery_without_reader(self):
        code = "synthetic-pair"
        token = "12345:" + "x" * 30
        message = {"message": {"chat": {"type": "private", "id": 77}, "from": {"id": 77}, "text": code}}
        response = Mock(status=200)
        response.read.side_effect = [
            json.dumps({"ok": True, "result": [message]}).encode(),
            b'{"ok":true,"result":true}',
        ]
        with (
            patch("desktop.network.http.client.HTTPSConnection") as https,
            patch("desktop.telegram_reader.TelegramClient") as reader,
            patch("desktop.runner.background", side_effect=inline),
        ):
            conn = https.return_value
            conn.getresponse.return_value = response
            w = self.window
            w.delivery.account = (token, network.pair(token, code))
            w.test_delivery()
            w.tick()
            reader.assert_not_called()
            self.assertEqual([c.args[0] for c in https.call_args_list], ["api.telegram.org"] * 2)
            self.assertEqual(
                [c.args[1].rsplit("/", 1)[-1] for c in conn.request.call_args_list],
                ["getUpdates", "sendMessage"],
            )
            payload = json.loads(conn.request.call_args.args[2])
            self.assertEqual(payload["chat_id"], 77)
            self.assertTrue(payload["link_preview_options"]["is_disabled"])
            w.shutdown()
            self.assertIsNone(w.delivery.account)
        self.assertNotIn(token.encode(), self.path.read_bytes())

    def test_chat_only_never_queries_markets(self):
        w = self.window
        core.save(self.db, rule())
        w.reload()
        reader = Mock()
        reader.submit.return_value = completed([listing(7900)])
        w.chats = scan.ChatScan(self.db, reader, CATALOG)
        with (
            patch("desktop.runner.background") as web,
            patch("desktop.network.telegram") as bot,
            patch("desktop.core.subscriptions.pages") as pages,
        ):
            w.tick()
            w.tick()
            pages.assert_not_called()
            web.assert_not_called()
            bot.assert_not_called()
        reader.submit.assert_called_once_with(reader.read, TOKEN)
        self.assertEqual(w.table.url(), LINK)
        self.assertTrue(scan.memory_only(self.db))

    def test_persistent_and_chat_paths_reject_mixed_payloads(self):
        cfg = core.criteria("TX16S", "", "", "", ["olx"], 3, [TOKEN])
        ident = core.save(self.db, cfg)
        token = (ident, 0)
        olx = core.plan(self.db, 0)[token][0]
        post = listing(7500)
        for key in ("api_hash", "session", "bot_token", "chat_title"):
            with self.assertRaises(ValueError):
                core.save(self.db, {**cfg, key: "private-value"})
        core.apply(self.db, token, {olx: [post], ("tg", LINK): [post]}, 5)
        self.assertFalse(list(core.summaries(cfg, [(post, None)])))
        scan.record(self.db, ident, cfg, CATALOG.sources[OTHER], [post], 6)
        scan.record(self.db, ident, cfg, SOURCE, [listing(8200)], 7)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_listings").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_ready").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM main.listings").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM main.events").fetchone()[0], 0)
        for path in self.path.parent.iterdir():
            for secret in (LINK, "hidden-seller", "private-value", SOURCE.title):
                self.assertNotIn(secret.encode(), path.read_bytes())

    def test_storage_requires_explicit_support(self):
        for mode, flags, expected in [
            (2, ["TEMP_STORE=1"], True),
            (2, ["TEMP_STORE=0"], False),
            (1, ["TEMP_STORE=1"], False),
            (2, [], False),
        ]:
            db = Mock()
            temp = Mock()
            temp.fetchone.return_value = (mode,)
            db.execute.side_effect = [temp, [(flag,) for flag in flags]]
            self.assertEqual(scan.memory_only(db), expected)

    def test_reader_requires_memory_storage(self):
        w = self.window
        with (
            patch("desktop.telegram_scan.memory_only", return_value=False),
            patch("desktop.window.Login") as login,
            patch("desktop.window.QMessageBox.warning") as warning,
        ):
            self.assertIsNone(w.connect_reader(w))
            login.assert_not_called()
            warning.assert_called_once()
        core.save(self.db, core.criteria("Books", "", "", "", ["olx"], 3))
        self.assertTrue(core.plan(self.db, 1))

    def test_cancel_pending_and_clear_sensitive_fields(self):
        dialog = Login(self.window)
        dialog.app_id.setText("123")
        dialog.key.setText("f" * 32)
        dialog.password.setText("synthetic")
        reader = Mock()
        dialog.reader = reader
        dialog.cancel_pending()
        reader.close.assert_called_once()
        for field in (dialog.key, dialog.password, dialog.app_id):
            field.undo()
            self.assertFalse(field.text())
        self.assertIsNone(dialog.reader)

    def test_source_hint_and_sign_out_discard_queue(self):
        w = self.window
        form = w.first
        form.chats = [TOKEN]
        form.sources["prom"].setChecked(True)
        self.assertIn("OLX і Prom", form.destination.text())
        form.sources["olx"].setChecked(False)
        self.assertNotIn("OLX", form.destination.text())
        form.sources["prom"].setChecked(False)
        self.assertIn("лише в чатах", form.destination.text())
        reader = Mock()
        w.chats = scan.ChatScan(self.db, reader, CATALOG)
        w.delivery.account = ("synthetic", CATALOG.owner)
        w.delivery.enqueue_chats(1, scan.phone_messages([(7200, None, LINK)]))
        with (
            patch("desktop.telegram_scan.forget", side_effect=RuntimeError("cleanup")),
            self.assertRaises(RuntimeError),
        ):
            w.disconnect_reader()
        reader.close.assert_called_once()
        self.assertFalse(w.delivery.queue)
        self.assertIsNone(w.chats)
