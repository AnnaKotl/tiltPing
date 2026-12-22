"""Sync owner rules and public match cards. Private history and account access stay on macOS."""

import asyncio
import json
import re
import time
from urllib.request import Request, build_opener

import batch
import monitor
import searches


def pull(path, ack=None, cards=None):
    config = json.loads(path.read_text())
    origin = config["ORIGIN"]
    if not re.fullmatch(r"https://[a-z0-9-]+\.up\.railway\.app", origin):
        raise ValueError("Invalid service origin")
    body = {"ack": ack}
    if cards is not None:
        body["cards"] = cards
    request = Request(
        origin + "/reader",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={
            "Authorization": "Bearer " + config["READER_SECRET"],
            "Content-Type": "application/json",
        },
    )
    with build_opener(monitor.NoRedirect).open(request, timeout=20) as response:
        return json.loads(response.read(100000))


def validate(data, local):
    if data.get("paused") is not False:
        return {}, None
    if len(data["rules"]) > searches.MAX_RULES:
        raise ValueError("Too many rules")
    result = {}
    for record in data["rules"]:
        sid = record["id"]
        if (
            type(sid) is not int
            or sid <= 0
            or type(record["enabled"]) is not bool
            or record["interval"] not in (30, 60, 180, 1440, 10080)
        ):
            raise ValueError("Invalid rule")
        rule = searches.imported(
            json.dumps(
                {
                    k: record[k]
                    for k in ("name", "any", "require", "budget_uah", "radio")
                    if record.get(k)
                }
            )
        )
        name = rule["name"]
        rule.update(
            enabled=record["enabled"],
            interval=record["interval"],
            id=sid,
            require=record.get("require") or [],
            budget_uah=record.get("budget_uah"),
        )
        result[sid] = {**local.get(name, {}), **rule}
    job = data.get("history")
    if job and (
        len(job) != 3
        or any(type(k) is not int for k in job)
        or job[0] < 1
        or job[1] not in result
        or job[2] not in searches.PERIODS
    ):
        raise ValueError("Invalid preview")
    return result, job


class FolderStore(monitor.Store):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS timetable(sid INTEGER PRIMARY KEY, slot INTEGER);
            CREATE TABLE IF NOT EXISTS held(sid INTEGER, text TEXT);
            CREATE TABLE IF NOT EXISTS nightbox(sid INTEGER, morning INTEGER, text TEXT);
        """)
        if "morning" not in {c[1] for c in self.db.execute("PRAGMA table_info(held)")}:
            self.db.execute("ALTER TABLE held ADD COLUMN morning INTEGER DEFAULT 0")
        self.hold = None

    def plan(self, rules, now):
        self.now = now
        self.active = {sid: r for sid, r in rules.items() if r["enabled"]}
        self.due = {}
        for sid, r in self.active.items():
            slot = (now - 18 * 60) // (r["interval"] * 60)
            saved = self.db.execute(
                "SELECT slot FROM timetable WHERE sid=?", (sid,)
            ).fetchone()
            if not saved or saved[0] != slot:
                self.due[sid] = slot
        with self.db:
            for (sid,) in self.db.execute(
                "SELECT sid FROM timetable UNION SELECT sid FROM held UNION SELECT sid FROM nightbox"
            ).fetchall():
                if sid not in self.active:
                    self.db.execute("DELETE FROM held WHERE sid=?", (sid,))
                    self.db.execute("DELETE FROM nightbox WHERE sid=?", (sid,))
                    self.db.execute("DELETE FROM timetable WHERE sid=?", (sid,))
        return list(self.active.values()) if self.due else []

    def telegram(self, rules, *args, posted_at=None):
        self.morning = monitor.digest_due(self.now)
        if not self.morning and posted_at is not None:
            self.morning = monitor.digest_due(posted_at)
        for rule in rules:
            self.hold = rule["id"]
            try:
                super().telegram([rule], *args)
            finally:
                self.hold = None

    def add(self, text):
        if self.hold is None:
            super().add(text)
        else:
            self.db.execute(
                "INSERT INTO held VALUES(?,?,?)", (self.hold, text, self.morning)
            )

    def release(self, ok):
        with self.db:
            for sid, slot in self.due.items():
                rows = self.db.execute(
                    "SELECT text,morning FROM held WHERE sid=? ORDER BY text LIKE ? DESC, rowid",
                    (sid, monitor.PIN + "%"),
                )
                for text, morning in rows:
                    deadline = monitor.digest_due(self.now) or morning
                    if deadline and monitor.public_card(text):
                        self.db.execute(
                            "INSERT INTO nightbox VALUES(?,?,?)", (sid, deadline, text)
                        )
                    else:
                        super().add(text)
                self.db.execute("DELETE FROM held WHERE sid=?", (sid,))
                if ok:
                    self.db.execute(
                        "INSERT OR REPLACE INTO timetable VALUES(?,?)", (sid, slot)
                    )

    async def upload(self, path, stop):
        while not stop.exists():
            rows = self.db.execute(
                "SELECT rowid,sid,morning,text FROM nightbox ORDER BY rowid LIMIT 12"
            ).fetchall()
            if not rows:
                return True
            try:
                response = await asyncio.to_thread(
                    pull, path, None, [r[1:] for r in rows]
                )
            except Exception as exc:
                print("Night sync pending", type(exc).__name__)
                return False
            if response.get("accepted") != len(rows):
                return False
            with self.db:
                self.db.executemany(
                    "DELETE FROM nightbox WHERE rowid=?", [(r[0],) for r in rows]
                )
        return False


async def run(config, stop, once):
    import history

    state = stop.parent
    path = state / "sync.json"
    done = state / "history-done.json"
    ack = json.loads(done.read_text()) if done.exists() else None
    data = await asyncio.to_thread(pull, path, ack)
    if data.get("paused") is not False or stop.exists():
        return 0
    local = {r["name"]: r for r in searches.catalog(monitor.ROOT, state)}
    rules, job = validate(data, local)
    with batch.exclusive(state):
        store = FolderStore(state / "watch.sqlite")
        try:
            batch.setup(store)
            history.check_cooldown(state)
            active = store.plan(rules, int(time.time()))
            if active:
                result = await once(store, active, json.loads(config.read_text()), stop)
            else:
                result = int(
                    not await batch.flush(store, stop, monitor.send, quiet_hours=True)
                )
            if not await store.upload(path, stop):
                result = 1
        finally:
            store.db.close()
    if job and job[0] != ack and not stop.exists():
        try:
            pages = await history.preview(rules[job[1]], job[2], asyncio.Event())
        except history.PreviewStopped as exc:
            pages = [str(exc)]
        if stop.exists():
            return result
        with batch.exclusive(state):
            store = monitor.Store(state / "watch.sqlite")
            try:
                with store.db:
                    previous = store.db.execute(
                        "SELECT coalesce(max(id),0) FROM queue"
                    ).fetchone()[0]
                    for page in pages[:5]:
                        store.add(page)
                    if len(pages) > 5:
                        store.add(
                            "Показано перші 25 збігів. Звузь пошук, щоб переглянути інші."
                        )
                searches.save(done, job[0])
                await asyncio.to_thread(pull, path, job[0])
                await batch.flush(store, stop, monitor.send, after=previous)
            finally:
                store.db.close()
    return result
