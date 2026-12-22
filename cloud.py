"""Single-process Railway app. No Telegram user credentials are accepted here."""

import asyncio
import hmac
import json
import os
import time
from contextlib import suppress
from pathlib import Path

from aiohttp import web

import monitor
import pilot
import subscriptions as sub


def memory_peak():
    try:
        return int((Path("/sys/fs/cgroup") / "memory.peak").read_text()) // (
            1024 * 1024
        )
    except (OSError, ValueError):
        return None


def guard(request, name):
    header = "X-Telegram-Bot-Api-Secret-Token" if name == "WEBHOOK" else "Authorization"
    expected = ("" if name == "WEBHOOK" else "Bearer ") + os.environ[name + "_SECRET"]
    if not hmac.compare_digest(
        request.headers.get(header, "").encode(), expected.encode()
    ):
        raise web.HTTPForbidden()


def snapshot(db, owner, now):
    db.execute("DELETE FROM history_jobs WHERE expires<=?", (now,))
    db.execute(
        "INSERT OR REPLACE INTO settings VALUES('reader',?)",
        (time.strftime("%d.%m %H:%M", time.gmtime(now)),),
    )
    if sub.settings(db, "stop"):
        return {"paused": True}
    job = db.execute(
        "SELECT h.id,h.sid,h.days FROM history_jobs h JOIN subs s ON s.id=h.sid WHERE s.uid=?",
        (owner,),
    ).fetchone()
    rules = []
    for r in sub.rules_for(db, owner):
        if "tg" in r["sources"] or job and job[1] == r["id"]:
            rules.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "any": r["any"],
                    **({"radio": r["radio"]} if r.get("radio") else {}),
                    "require": r.get("require", []),
                    "budget_uah": r.get("budget_uah"),
                    "interval": r["interval"],
                    "enabled": "tg" in r["sources"] and r.get("enabled", True),
                }
            )
    return {"paused": False, "rules": rules, "history": job}


class Service:
    def __init__(self, db, owner):
        self.db, self.owner = db, owner
        self.scan_event = asyncio.Event()
        self.mail_event = asyncio.Event()
        self.busy = False

    async def health(self, request):
        self.db.execute("SELECT 1").fetchone()
        return web.json_response({"ok": True})

    async def tick(self, request):
        guard(request, "CLOCK")
        now = int(time.time())
        with self.db:
            if sub.quota(self.db, "tick", 1, 60, now):
                self.db.execute(
                    "INSERT OR REPLACE INTO settings VALUES('tick',?)", (str(now),)
                )
                self.scan_event.set()
                self.mail_event.set()
        return web.Response(status=202)

    def catch_up(self):
        if sub.settings(self.db, "stop"):
            return
        if self.db.execute("SELECT 1 FROM subs WHERE preview=1").fetchone():
            self.scan_event.set()
            return
        if self.busy or self.scan_event.is_set():
            return
        rows = self.db.execute("SELECT cfg FROM subs WHERE due<=?", (int(time.time()),))
        if any(json.loads(raw).get("enabled", True) for (raw,) in rows):
            self.scan_event.set()

    async def reader(self, request):
        guard(request, "READER")
        body = await request.json()
        with self.db:
            if type(body.get("ack")) is int:
                self.db.execute("DELETE FROM history_jobs WHERE id=?", (body["ack"],))
            data = snapshot(self.db, self.owner, int(time.time()))
            self.catch_up()
        return web.json_response(data, headers={"Cache-Control": "no-store"})

    async def webhook(self, request):
        guard(request, "WEBHOOK")
        try:
            event = await request.json()
            if not isinstance(event, dict) or type(event.get("update_id")) is not int:
                raise web.HTTPBadRequest()
            with self.db:
                reply = pilot.handle(self.db, event, self.owner)
                if reply:
                    query = event.get("callback_query", {})
                    mid = query.get("message", {}).get("message_id")
                    self.db.execute(
                        "DELETE FROM replies WHERE uid=? AND attempts>0",
                        (reply["chat_id"],),
                    )
                    self.db.execute(
                        "INSERT INTO replies(uid,data,mid) VALUES(?,?,?)",
                        (reply["chat_id"], json.dumps(reply), mid),
                    )
                    self.mail_event.set()
                    self.catch_up()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise web.HTTPBadRequest() from None
        if reply and query.get("id"):
            return web.json_response(
                {"method": "answerCallbackQuery", "callback_query_id": query["id"]}
            )
        return web.Response()

    async def inspect(self, request):
        guard(request, "CLOCK")
        counts = {
            k: self.db.execute("SELECT count(*) FROM " + k).fetchone()[0]
            for k in (
                "seen",
                "initialized",
                "subs",
                "members",
                "deliveries",
                "replies",
                "history_jobs",
            )
        }
        checks = self.db.execute(
            "SELECT checked,report FROM subs WHERE uid=? AND name=?",
            (self.owner, "TX16S"),
        ).fetchone()
        return web.json_response(
            {
                "counts": counts,
                "primary": checks,
                "busy": self.busy,
                "peak_mib": memory_peak(),
                "reader": sub.settings(self.db, "reader"),
                "tick": sub.settings(self.db, "tick"),
                "paused": bool(sub.settings(self.db, "stop")),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def scans(self):
        while True:
            await self.scan_event.wait()
            self.scan_event.clear()
            self.busy = True
            started = time.monotonic()
            try:
                async with asyncio.timeout(300):
                    await sub.cycle(self.db, self.owner)
            except Exception as exc:
                print("Cycle failed", type(exc).__name__)
            finally:
                self.mail_event.set()
                self.busy = False
                elapsed = time.monotonic() - started
                print(f"Cycle duration_s={elapsed:.1f} container_peak_mib={memory_peak()}")

    def next_message(self, skip):
        for table, fields in [("replies", "data,mid"), ("deliveries", "payload,NULL")]:
            if table == "deliveries" and sub.settings(self.db, "stop"):
                continue
            for row in self.db.execute(
                f"SELECT id,uid,{fields},attempts FROM {table} WHERE attempts<5 ORDER BY attempts,id"
            ):
                if row[1] not in skip:
                    return (table, *row)

    async def deliver(self):
        while True:
            await self.mail_event.wait()
            self.mail_event.clear()
            skip = set()
            for _ in range(60):
                entry = self.next_message(skip)
                if not entry:
                    break
                table, key, uid, raw, mid, attempts = entry
                payload = (
                    json.loads(raw)
                    if table == "replies"
                    else {
                        "chat_id": uid,
                        "text": raw,
                        "link_preview_options": {"is_disabled": True},
                    }
                )
                try:
                    if self.db.execute(
                        "SELECT 1 FROM members WHERE uid=?", (uid,)
                    ).fetchone():
                        if mid and attempts == 0:
                            try:
                                await asyncio.to_thread(
                                    monitor.api,
                                    "editMessageText",
                                    dict(payload, message_id=mid),
                                )
                            except Exception:
                                await asyncio.to_thread(
                                    monitor.api, "sendMessage", payload
                                )
                        else:
                            await asyncio.to_thread(monitor.api, "sendMessage", payload)
                except Exception as exc:
                    print("Delivery retry", type(exc).__name__)
                    skip.add(uid)
                    with self.db:
                        self.db.execute(
                            f"UPDATE {table} SET attempts=attempts+1 WHERE id=?", (key,)
                        )
                    continue
                with self.db:
                    self.db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
                if table == "deliveries":
                    await asyncio.sleep(1.05)

    async def lifecycle(self, app):
        tasks = [asyncio.create_task(self.scans()), asyncio.create_task(self.deliver())]
        print("Private HTTP service ready", flush=True)
        self.mail_event.set()
        self.catch_up()
        yield
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
        self.db.close()

    def app(self):
        app = web.Application(client_max_size=65536)
        app.add_routes(
            [
                web.get("/health", self.health),
                web.post("/tick", self.tick),
                web.post("/reader", self.reader),
                web.post("/bot", self.webhook),
                web.get("/status", self.inspect),
            ]
        )
        app.cleanup_ctx.append(self.lifecycle)
        return app


def main():
    owner = int(os.environ["CHAT_ID"])
    keys = {os.environ[k + "_SECRET"] for k in ("WEBHOOK", "CLOCK", "READER")}
    if (
        owner <= 0
        or len(keys) != 3
        or min(map(len, keys)) < 32
        or not os.environ["BOT_TOKEN"]
        or not os.environ["BOT_USERNAME"]
    ):
        raise SystemExit("Missing or invalid private service configuration")
    path = monitor.STATE / "watch.sqlite"
    monitor.STATE.mkdir(exist_ok=True, mode=0o700)
    db = monitor.Store(path).db
    db.execute("PRAGMA journal_mode=WAL")
    seed = (
        json.loads(os.environ["SEED_RULES"])
        if os.getenv("SEED_RULES")
        else monitor.read_config()[0]
    )
    sub.setup(db, owner, seed, int(time.time()))
    pilot.setup(db)
    web.run_app(
        Service(db, owner).app(),
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        access_log=None,
        print=None,
    )


if __name__ == "__main__":
    main()
