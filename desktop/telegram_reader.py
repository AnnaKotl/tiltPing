"""One account in memory. Telegram I/O stays on a dedicated asyncio loop."""

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass
from threading import Thread
from time import monotonic, time

from telethon import TelegramClient, errors, functions, types, utils
from telethon.sessions import MemorySession

import sites
from desktop.i18n import t


@dataclass(frozen=True)
class Source:
    token: str
    title: str
    kind: str
    folders: tuple[int, ...]


@dataclass(frozen=True)
class Catalog:
    owner: int
    folders: dict[int, str]
    sources: dict[str, Source]


@dataclass(frozen=True)
class Failure:
    message: str


def includes(folder, dialog, broadcast):
    peer_id = dialog.id
    if any(utils.get_peer_id(p) == peer_id for p in getattr(folder, "exclude_peers", ())):
        return False
    if any(utils.get_peer_id(p) == peer_id for p in folder.pinned_peers + folder.include_peers):
        return True
    if not getattr(folder, "broadcasts" if broadcast else "groups", False):
        return False
    if folder.exclude_archived and dialog.archived:
        return False
    if folder.exclude_read and not (dialog.unread_count or dialog.dialog.unread_mark):
        return False
    if folder.exclude_muted:
        muted = getattr(dialog.dialog.notify_settings, "mute_until", None)
        if muted and muted.timestamp() > time():
            return False
    return True


def eligible(entity):
    if not isinstance(entity, (types.Chat, types.Channel)):
        return False
    if any(
        getattr(entity, flag, False)
        for flag in ("left", "deactivated", "migrated_to", "scam", "fake", "noforwards", "restricted")
    ):
        return False
    return isinstance(entity, types.Chat) or entity.broadcast or entity.megagroup


async def catalog(client, owner):
    response = await client(functions.messages.GetDialogFiltersRequest())
    folders = [
        f for f in response.filters if isinstance(f, (types.DialogFilter, types.DialogFilterChatlist))
    ]
    sources, peers, names = {}, {}, {}
    async for dialog in client.iter_dialogs(ignore_migrated=True):
        entity = dialog.entity
        if not eligible(entity):
            continue
        broadcast = bool(getattr(entity, "broadcast", False))
        memberships = tuple(f.id for f in folders if includes(f, dialog, broadcast))
        token = hashlib.sha256(f"tiltPing:{owner}:{dialog.id}".encode()).hexdigest()
        title = re.sub(r"[\u202a-\u202e\u2066-\u2069]", "", " ".join(entity.title.split()))[:120]
        kind = "Канал" if broadcast else "Група"
        if isinstance(entity, types.Chat):
            kind = "Група без посилань"
        sources[token] = Source(token, title, kind, memberships)
        peers[token] = dialog.input_entity
    used = {i for source in sources.values() for i in source.folders}
    for folder in folders:
        if folder.id in used:
            names[folder.id] = getattr(folder.title, "text", folder.title)
    return Catalog(owner, names, sources), peers


async def recent(client, peer, token):
    if not isinstance(peer, (types.InputPeerChannel, types.InputPeerChat)):
        raise TypeError("Unsupported chat")
    entity = await client.get_entity(peer)
    if not eligible(entity) or utils.get_peer_id(entity) != utils.get_peer_id(peer):
        raise ValueError("Unavailable chat")
    cards = []
    async for msg in client.iter_messages(peer, limit=100):
        text = getattr(msg, "message", None) or ""
        if (
            not text.strip()
            or msg.id <= 0
            or getattr(msg, "noforwards", False)
            or getattr(msg, "action", None)
            or msg.chat_id != utils.get_peer_id(peer)
        ):
            continue
        # Numeric links cannot later point at an account that acquired the old username.
        link = f"https://t.me/c/{entity.id}/{msg.id}" if isinstance(entity, types.Channel) else ""
        try:
            amount = sites.hryvnia(text)
        except ValueError:
            amount = None
        if amount and amount > 999_999_999:
            amount = None
        cards.append(sites.Item(f"tg/{token}/{msg.id}", text, amount, link))
    return cards


class Reader:
    """The UI holds opaque IDs and a catalog only. Never print RPC exceptions."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = Thread(target=self.loop.run_forever, daemon=True, name="tiltPing reader")
        self.thread.start()
        self.client = None
        self.peers = {}
        self.owner = None
        self.ticket = None
        self.cooldown = 0
        self.pending = None

    def submit(self, action, *args):
        future = asyncio.run_coroutine_threadsafe(self._call(action, *args), self.loop)
        self.pending = future
        future.add_done_callback(self._release)
        return future

    def _release(self, future):
        if self.pending is future:
            self.pending = None

    async def _call(self, action, *args):
        try:
            if monotonic() < self.cooldown:
                return Failure(t("Telegram обмежив частоту запитів. Спробуй пізніше."))
            return await asyncio.wait_for(action(*args), 120 if action == self.list_sources else 55)
        except errors.SessionPasswordNeededError:
            return "password"
        except errors.PasswordHashInvalidError:
            return Failure(t("Неправильний пароль двоетапної перевірки."))
        except errors.FloodWaitError as wait:
            self.cooldown = monotonic() + wait.seconds
            return Failure(t("Telegram просить зачекати {n} с.", n=wait.seconds))
        except errors.ApiIdInvalidError:
            return Failure(t("Перевір API ID та API Hash."))
        except TimeoutError:
            return Failure(t("Час очікування минув. Спробуй ще раз."))
        except Exception:  # noqa: BLE001 -- keep RPC data off the UI and out of logs.
            return Failure(t("Не вдалося підключитися. Перевір мережу й доступ до Telegram."))

    async def start(self, api_id, api_hash):
        if not re.fullmatch("[1-9][0-9]{0,9}", api_id) or not re.fullmatch("[0-9a-fA-F]{32}", api_hash):
            raise ValueError("Invalid Telegram application")
        logger = logging.getLogger("tiltping.telegram")
        if not logger.handlers:
            logger.addHandler(logging.NullHandler())
        logger.propagate = False
        self.client = TelegramClient(
            MemorySession(),
            int(api_id),
            api_hash,
            device_model="tiltPing Desktop",
            base_logger=logger,
            request_retries=1,
            connection_retries=1,
            flood_sleep_threshold=0,
            catch_up=False,
        )
        await self.client.connect()
        self.ticket = await self.client.qr_login()
        return self.ticket.url

    async def confirm(self):
        try:
            user = await self.ticket.wait()
        finally:
            self.ticket = None
        return await self.authorized(user)

    async def unlock(self, password):
        return await self.authorized(await self.client.sign_in(password=password))

    async def authorized(self, user):
        self.owner = user.id
        await self.client.set_receive_updates(False)
        return "authorized"

    async def list_sources(self):
        result, peers = await catalog(self.client, self.owner)
        self.peers = peers
        return result

    async def read(self, token):
        if token not in self.peers:
            return Failure("Чат недоступний.")
        if not self.client.is_connected():
            await self.client.connect()
        return await recent(self.client, self.peers[token], token)

    async def _close(self):
        try:
            if self.client:
                try:
                    if not self.owner and not self.client.is_connected():
                        return True
                    return await asyncio.wait_for(self.client.log_out(), 4)
                finally:
                    await self.client.disconnect()
            return True
        finally:
            self.peers.clear()
            self.ticket = self.owner = self.client = None

    def close(self):
        pending = self.pending
        if pending:
            pending.cancel()
        done = asyncio.run_coroutine_threadsafe(self._close(), self.loop)
        try:
            return done.result(timeout=6)
        except Exception:  # noqa: BLE001 -- a failed logout needs a manual Devices check.
            return False
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=1)
            if not self.thread.is_alive():
                self.loop.close()
