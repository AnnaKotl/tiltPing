"""Exercise the reader against synthetic Telegram objects, without a live account."""

import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from PySide6.QtWidgets import QApplication
from telethon import errors, types, utils
from telethon.sessions import MemorySession

import sites
from desktop import core
from desktop import telegram_reader as tg
from desktop import telegram_scan as scan
from desktop.chat_dialogs import Login, Picker, qr_image
from desktop.window import Window

TOKEN = "c" * 64
OTHER = "b" * 64
SOURCE = tg.Source(TOKEN, "SampleOnly", "Канал", (2,))
CATALOG = tg.Catalog(
    123, {2: "Ринок", 3: "Інше"}, {TOKEN: SOURCE, OTHER: tg.Source(OTHER, "Другий", "Група", (3,))}
)
LINK = "https://t.me/c/24/1"


def rule(notify=False, peer=TOKEN):
    return core.criteria("TX16S", "ELRS", "чохол", "8500", [], 3, [peer], notify)


def listing(amount, ident=1):
    return sites.Item(
        f"tg/{TOKEN}/{ident}", "TX16S ELRS hidden-seller", amount, f"https://t.me/c/24/{ident}"
    )


async def sequence(*items):
    for item in items:
        yield item


def channel(ident=24, **flags):
    return types.Channel(ident, "Ринок", types.ChatPhotoEmpty(), None, **flags)


def completed(value):
    f = Future()
    f.set_result(value)
    return f


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_mixed_folders_and_accounts(self):
        private = types.Chat(9, "Books", types.ChatPhotoEmpty(), 2, None, 1)
        items = [
            channel(broadcast=True),
            channel(25, megagroup=True),
            private,
            types.User(5),
            types.User(6, bot=True),
            channel(7, broadcast=True, noforwards=True),
            channel(8, left=True, broadcast=True),
        ]

        def dialog(e):
            return NS(
                entity=e,
                id=utils.get_peer_id(e),
                input_entity=utils.get_input_peer(e, check_hash=False),
                archived=e.id == 9,
                unread_count=1,
                dialog=NS(unread_mark=False),
            )

        client = AsyncMock()
        client.iter_dialogs = Mock(side_effect=lambda **kw: sequence(*(dialog(e) for e in items)))
        client.return_value = NS(
            filters=[
                types.DialogFilterDefault(),
                types.DialogFilter(
                    2,
                    types.TextWithEntities("Ринок", []),
                    [types.InputPeerChat(9)],
                    [],
                    [types.InputPeerChannel(25, 1)],
                    groups=True,
                    broadcasts=True,
                    exclude_archived=True,
                ),
                types.DialogFilterChatlist(
                    3, types.TextWithEntities("Обмін", []), [], [types.InputPeerChannel(25, 1)]
                ),
            ]
        )
        result, peers = await tg.catalog(client, 123)
        self.assertEqual(result.folders, {2: "Ринок", 3: "Обмін"})
        self.assertEqual(len(peers), 3)
        self.assertEqual(
            {utils.get_peer_id(p): result.sources[k].folders for k, p in peers.items()},
            {-1000000000024: (2,), -1000000000025: (3,), -9: (2,)},
        )
        again, _ = await tg.catalog(client, 123)
        self.assertEqual(again, result)
        other, _ = await tg.catalog(client, 124)
        self.assertTrue(result.sources.keys().isdisjoint(other.sources))

    async def test_posts_only_in_requested_peer(self):
        peer = types.InputPeerChannel(24, 1)
        owner = utils.get_peer_id(peer)
        client = Mock()
        client.get_entity = AsyncMock(return_value=channel(megagroup=True))
        client.iter_messages.return_value = sequence(
            NS(id=1, message="TX16S 8 500 грн", chat_id=owner),
            NS(id=2, message="secret", chat_id=-9),
            NS(id=3, message="protected", noforwards=True),
            NS(id=4, message="service", action=True),
            NS(id=5, message=None),
            NS(id=6, message="9" * 50 + " грн", chat_id=owner),
        )
        cards = await tg.recent(client, peer, TOKEN)
        client.iter_messages.assert_called_once_with(peer, limit=100)
        self.assertEqual(
            [(c.price, c.url) for c in cards], [(8500, LINK), (None, "https://t.me/c/24/6")]
        )
        client.get_entity.return_value = channel(megagroup=True, noforwards=True)
        with self.assertRaises(ValueError):
            await tg.recent(client, peer, TOKEN)
        with self.assertRaises(TypeError):
            await tg.recent(client, types.InputPeerUser(5, 0), TOKEN)
        self.assertEqual(client.iter_messages.call_count, 1)

    async def test_small_groups(self):
        client = Mock()
        client.get_entity = AsyncMock(
            return_value=types.Chat(9, "Books", types.ChatPhotoEmpty(), 2, None, 1)
        )
        client.iter_messages.return_value = sequence(NS(id=1, chat_id=-9, message="TX16S ELRS"))
        items = await tg.recent(client, types.InputPeerChat(9), TOKEN)
        self.assertEqual(items[0].url, "")
        self.assertNotIn("href", next(scan.phone_messages([(None, None, "")])))


class ReaderTests(unittest.TestCase):
    def test_qr_password_and_logout(self):
        client = AsyncMock()
        client.qr_login.return_value = NS(
            url="tg://login?token=demo",
            wait=AsyncMock(side_effect=errors.SessionPasswordNeededError(None)),
        )
        client.sign_in.return_value = NS(id=123)
        client.log_out.return_value = True
        with patch.object(tg, "TelegramClient", return_value=client) as make:
            r = tg.Reader()
            try:
                self.assertIn("tg://", r.submit(r.start, "123", "a" * 32).result(5))
                self.assertIsInstance(make.call_args.args[0], MemorySession)
                self.assertEqual(r.submit(r.confirm).result(5), "password")
                self.assertEqual(r.submit(r.unlock, "test-only").result(5), "authorized")
                client.set_receive_updates.assert_awaited_once_with(False)
                self.assertIsInstance(r.submit(r.read, OTHER).result(5), tg.Failure)
                client.iter_messages.assert_not_called()
            finally:
                self.assertTrue(r.close())
            client.log_out.assert_awaited_once()
            client.disconnect.assert_awaited_once()
            self.assertFalse(r.thread.is_alive())

    def test_cooldown_and_sanitization(self):
        r = tg.Reader()
        try:
            bad = AsyncMock(side_effect=ValueError("private input"))
            self.assertNotIn("private input", r.submit(bad).result(5).message)
            wait = AsyncMock(side_effect=errors.FloodWaitError(request=None, capture=180))
            self.assertIn("180", r.submit(wait).result(5).message)
            self.assertIsInstance(r.submit(wait).result(5), tg.Failure)
            wait.assert_awaited_once()
        finally:
            r.close()


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.db = core.database(":memory:")
        self.addCleanup(self.db.close)
        self.ident = core.save(self.db, rule())

    def test_tg_only_and_no_unsafe_links(self):
        self.assertFalse(core.plan(self.db, 0))
        self.assertTrue(core.valid_link("tg", LINK))
        for url in ("", LINK + "?send", LINK + "/x", "https://t.me/bot", "https://t.me.evil/c/24/1"):
            self.assertFalse(core.valid_link("tg", url))
        with self.assertRaises(ValueError):
            rule(peer="@name")

    def test_history_never_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.db"
            db = core.database(path)
            try:
                i = core.save(db, rule())
                self.assertFalse(scan.record(db, i, rule(), SOURCE, [listing(9500)], 5))
                self.assertFalse(scan.record(db, i, rule(), SOURCE, [listing(9500)], 6))
                delta = scan.record(db, i, rule(), SOURCE, [listing(7500), listing(7000, 2)], 7)
                self.assertEqual(len(delta), 2)
                msg = next(scan.phone_messages(delta))
                self.assertIn("9 500 грн → 7 500 грн", msg)
                self.assertIn(LINK, msg)
                for secret in ("SampleOnly", "hidden-seller", "TX16S"):
                    self.assertNotIn(secret, msg)
                self.assertEqual(db.execute("SELECT count(*) FROM all_events").fetchone()[0], 2)
            finally:
                db.close()
            for secret in ("SampleOnly", "hidden-seller", LINK):
                self.assertNotIn(secret.encode(), path.read_bytes())
            db = core.database(path)
            try:
                self.assertEqual(db.execute("SELECT count(*) FROM all_listings").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM all_events").fetchone()[0], 0)
                self.assertIn(TOKEN, db.execute("SELECT cfg FROM watches").fetchone()[0])
            finally:
                db.close()

    def test_shared_read_and_stale_guard(self):
        other = core.save(self.db, rule(True))
        reader = Mock()
        reader.submit.return_value = completed([listing(7000)])
        jobs = scan.ChatScan(self.db, reader, CATALOG)
        jobs.tick(10)
        core.toggle(self.db, self.ident)
        self.assertEqual(jobs.tick(11), {other: ([], True)})
        reader.submit.assert_called_once_with(reader.read, TOKEN)
        self.assertEqual(self.db.execute("SELECT watch FROM tg_listings").fetchone()[0], other)
        core.save(self.db, rule(peer=OTHER), other)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_listings").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_ready").fetchone()[0], 0)

    def test_missing_peer_skipped_and_deleted_state_cleaned(self):
        r = Mock()
        s = scan.ChatScan(self.db, r, tg.Catalog(1, {}, {}))
        s.tick(1)
        r.submit.assert_not_called()
        self.assertIn("акаунт", s.status((self.ident, 0)))
        scan.record(self.db, self.ident, rule(), SOURCE, [listing(5000)], 10)
        self.db.execute("DELETE FROM watches")
        self.assertEqual(self.db.execute("SELECT count(*) FROM tg_listings").fetchone()[0], 0)

    def test_folder_picker_login_and_cancel(self):
        app = QApplication.instance() or QApplication([])
        picker = Picker(None, CATALOG, [], False)
        picker.folder.setCurrentIndex(2)
        picker.all.click()
        self.assertEqual(picker.selection, {TOKEN})
        picker.folder.setCurrentIndex(0)
        picker.find.setText("друг")
        picker.all.click()
        self.assertEqual(picker.selection, {TOKEN, OTHER})
        picker.none.click()
        self.assertEqual(picker.selection, {TOKEN})
        self.assertFalse(picker.send.isChecked())
        self.assertFalse(qr_image("tg://login?token=dummy").isNull())
        dialog = Login(None)
        dialog.key.setText("a" * 32)
        dialog.reject()
        self.assertFalse(dialog.key.text())
        app.processEvents()

    def test_opt_in_same_account_only_and_logout(self):
        app = QApplication.instance() or QApplication([])
        w = Window(self.db)
        w.timer.stop()
        self.addCleanup(w.close)
        reader = Mock()
        w.chats = scan.ChatScan(self.db, reader, CATALOG)
        w.delivery.account = ("mock", 999)
        with patch.object(w.delivery, "tick"), patch.object(w.chats, "tick") as tick:
            tick.return_value = {self.ident: ([(7500, 9500, LINK)], True)}
            w.tick()
            self.assertFalse(w.delivery.queue)
            w.delivery.account = ("mock", 123)
            tick.return_value = {self.ident: ([(7500, 9500, LINK)], False)}
            w.tick()
            self.assertFalse(w.delivery.queue)
            tick.return_value = {self.ident: ([(7500, 9500, LINK)], True)}
            w.tick()
            self.assertEqual(len(w.delivery.queue), 1)
        scan.record(self.db, self.ident, rule(), SOURCE, [listing(8000)], 1)
        w.render()
        self.assertEqual(w.table.url(), LINK)
        w.disconnect_reader()
        self.assertFalse(w.delivery.queue)
        self.assertEqual(w.table.rowCount(), 0)
        reader.close.assert_called_once()
        app.processEvents()
