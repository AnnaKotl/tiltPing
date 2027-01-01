"""Session-only Telegram matches. One recent-history request per selected peer per batch."""

import json
import re
from html import escape
from time import monotonic

import monitor
from desktop import core, marks
from desktop.i18n import t
from desktop import activity
from desktop.telegram_reader import Failure


def setup(db):
    db.executescript("""
        PRAGMA temp_store=MEMORY;
        CREATE TEMP TABLE tg_ready(watch INTEGER, peer TEXT, PRIMARY KEY(watch,peer));
        CREATE TEMP TABLE tg_listings AS SELECT * FROM listings LIMIT 0;
        CREATE UNIQUE INDEX temp.tg_key ON tg_listings(watch,key);
        CREATE TEMP TABLE tg_events AS SELECT * FROM events LIMIT 0;
        CREATE INDEX temp.tg_history ON tg_events(watch,key);
        CREATE TEMP VIEW all_listings AS SELECT * FROM listings UNION ALL SELECT * FROM tg_listings;
        CREATE TEMP VIEW all_events AS SELECT * FROM events UNION ALL SELECT * FROM tg_events;
        CREATE TEMP TRIGGER clear_chats AFTER DELETE ON main.watches BEGIN
          DELETE FROM tg_listings WHERE watch=old.id;
          DELETE FROM tg_events WHERE watch=old.id;
          DELETE FROM tg_ready WHERE watch=old.id;
        END;
    """)


def memory_only(db):
    # SQLITE_TEMP_STORE=0 overrides PRAGMA even when the requested value reads back as 2.
    mode = db.execute("PRAGMA temp_store").fetchone()
    return bool(
        mode
        and mode[0] == 2
        and any(
            row[0] in {"TEMP_STORE=1", "TEMP_STORE=2", "TEMP_STORE=3"}
            for row in db.execute("PRAGMA compile_options")
        )
    )


def forget(db, ident=None):
    for table in ("tg_ready", "tg_listings", "tg_events", "tg_marks", "tg_observations"):
        db.execute(f"DELETE FROM {table} WHERE ? IS NULL OR watch=?", (ident, ident))


def record(db, ident, cfg, source, cards, now):
    if source.token not in cfg.get("chats", ()) or not memory_only(db):
        return []
    ready = db.execute(
        "SELECT 1 FROM tg_ready WHERE watch=? AND peer=?", (ident, source.token)
    ).fetchone()
    alerts = []
    with db:
        for item in reversed(cards):
            if not item.key.startswith(f"tg/{source.token}/") or not monitor.matches(
                cfg, item.title
            ):
                continue
            if item.url and not core.valid_link("tg", item.url):
                continue
            old = db.execute(
                "SELECT tracked FROM tg_listings WHERE watch=? AND key=?", (ident, item.key)
            ).fetchone()
            _, tracked = monitor.price_change(cfg, item, old)
            text = re.sub(r"[\u202a-\u202e\u2066-\u2069]", "", " ".join(item.title.split()))
            title = f"{source.title} · {text[:200]}"
            db.execute(
                "INSERT OR REPLACE INTO tg_listings VALUES(?,?,?,?,?,?,?)",
                (ident, item.key, title, item.url, item.price, tracked, now),
            )
            previous = core.prior(item, old, tracked)
            marks.remember(db, ident, item.key, item.title)
            activity.observe(
                db,
                ident,
                item.key,
                now,
                item.price if tracked else None,
                (previous or (ready and not old)) and core.in_budget(cfg, item),
            )
            if previous or (ready and not old):
                db.execute(
                    "INSERT INTO tg_events VALUES(NULL,?,?,?,?,?,?,?)",
                    (ident, item.key, title, item.url, item.price, previous, now),
                )
                if core.should_notify(cfg, item, previous, not old) and not marks.silent(
                    db, ident, item.key
                ):
                    alerts.append((item.price, previous, item.url))
        db.execute("INSERT OR IGNORE INTO tg_ready VALUES(?,?)", (ident, source.token))
    return alerts


def phone_messages(alerts):
    # No search phrases, chat names, seller text or media leave through the bot.
    blocks = []
    for amount, previous, url in alerts:
        cost = (core.price(previous) + " → " if previous else t("Нове · ")) + core.price(amount)
        block = f"<b>{cost}</b>"
        if url and core.valid_link("tg", url):
            block += f'\n<a href="{escape(url)}">{t("Відкрити в Telegram")} ↗</a>'
        else:
            block += t("\nГрупа без посилань · переглянь на ПК")
        blocks.append(block)
        if len(blocks) == 12:
            yield "\n\n".join(blocks)
            blocks.clear()
    if blocks:
        yield "\n\n".join(blocks)


class ChatScan:
    def __init__(self, db, reader, catalog):
        self.db = db
        self.reader = reader
        self.catalog = catalog
        self.jobs = {}
        self.schedule = {}
        self.problem = {}
        self.pending = None
        self.next_request = 0
        self.manual = set()
        self.discard_pending = False

    def clear(self):
        self.jobs.clear()
        self.schedule.clear()
        self.problem.clear()
        self.manual.clear()
        self.discard_pending = self.pending is not None

    def busy(self, token):
        return token in self.manual or any(token in batch for batch in self.jobs.values())

    def start(self, now):
        scheduled = set()
        for row in self.db.execute("SELECT id,rev,cfg,active FROM watches"):
            token = row["id"], row["rev"]
            cfg = json.loads(row["cfg"])
            if not cfg.get("chats") or (
                token not in self.manual
                and (not row["active"] or self.schedule.get(token, (0, 0))[1] > now)
            ):
                continue
            self.problem.pop(token, None)
            self.schedule[token] = (0, now + cfg["minutes"] * 60)
            for peer in cfg["chats"]:
                if peer not in self.catalog.sources:
                    self.problem[token] = "Перевір акаунт і вибрані чати."
                    continue
                self.jobs.setdefault(peer, []).append(token)
                scheduled.add(token)
        self.manual.intersection_update(scheduled)

    def active(self, token):
        return core.current(self.db, token, token in self.manual)

    def finish(self, tokens):
        for token in tokens:
            if not any(token in pending for pending in self.jobs.values()):
                self.manual.discard(token)

    def tick(self, now):
        if self.discard_pending:
            if not self.pending[1].done():
                return {}
            self.pending = None
            self.discard_pending = False
        if not self.jobs:
            self.start(now)
        reports = {}
        if self.pending:
            peer, future = self.pending
            if not future.done():
                return reports
            self.pending = None
            cards = future.result()
            tokens = self.jobs.pop(peer)
            for token in tokens:
                row = self.active(token)
                if not row:
                    continue
                cfg = json.loads(row[0])
                if isinstance(cards, Failure):
                    self.problem[token] = cards.message
                    alerts = []
                else:
                    alerts = record(self.db, token[0], cfg, self.catalog.sources[peer], cards, now)
                reports[token[0]] = (alerts, cfg.get("chat_alerts") is True)
                self.schedule[token] = (now, now + cfg["minutes"] * 60)
            self.finish(tokens)
        if self.jobs and monotonic() >= self.next_request:
            peer = next(iter(self.jobs))
            if not any(self.active(token) for token in self.jobs[peer]):
                self.finish(self.jobs.pop(peer))
            else:
                self.pending = peer, self.reader.submit(self.reader.read, peer)
                self.next_request = monotonic() + 1.5
        return reports

    def status(self, token, paused=False):
        if token in self.problem:
            return t(self.problem[token])
        if self.busy(token):
            return t("Перевіряю чати…")
        checked, due = self.schedule.get(token, (0, 0))
        if not checked:
            return t("Очікує перевірки")
        from desktop.results import stamp

        if paused:
            return t("Перевірено ") + stamp(checked)
        return t("Перевірено {last} · далі {next}", last=stamp(checked), next=stamp(due))
