"""Shared rules and bounded website scans. Only the owner can use the local reader."""

import asyncio
import json
import re
import time
from dataclasses import asdict
from urllib.parse import quote

import monitor
import sites

INTERVALS = {30: "30 хв", 60: "1 год", 180: "3 год", 1440: "Доба", 10080: "Тиждень"}
LABELS = {"olx": "OLX", "prom": "Prom", "shafa": "Shafa"}
SITES = {k: v for k, v in LABELS.items() if k not in sites.PAUSED}
FIELDS = (
    "name",
    "any",
    "radio",
    "require",
    "exclude",
    "budget_uah",
    "enabled",
    "interval",
    "sources",
    *LABELS,
)
LIMIT = 3
CACHE_TTL = 600


def available(rule):
    return [k for k in rule["sources"] if k in SITES or k == "tg"]


def clean(rule):
    return {k: rule[k] for k in FIELDS if k in rule}


def pages(rule):
    sources = rule.get("sources", SITES)
    for site, url in sites.pages(rule):
        if site in sources:
            yield site, url
    terms = list(
        dict.fromkeys(re.sub(r"[^\w]+", "-", v.lower()).strip("-") for v in rule["any"])
    )
    terms = [t for t in terms if t][:3]
    if radio := rule.get("radio"):
        model = radio["model"].lower()
        terms = (
            ["radiomaster-" + model, "пульт-" + model]
            if model in ("pocket", "boxer")
            else [model, "tx-" + model[2:]]
        )
    for site in SITES:
        if site not in sources or rule.get(site):
            continue
        for term in terms[: 2 if site != "shafa" else 1]:
            if site == "prom":
                yield (
                    site,
                    "https://prom.ua/ua/search?search_term="
                    + quote(term.replace("-", " ")),
                )
            elif site == "shafa":
                yield (
                    site,
                    "https://shafa.ua/uk/clothes?search_text="
                    + quote(term.replace("-", " ")),
                )
            else:
                yield site, sites.SITES[site][0].format(quote(term))


def setup(db, owner, rules, now):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS subs(
          id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, name TEXT NOT NULL,
          cfg TEXT NOT NULL, due INTEGER DEFAULT 0, preview INTEGER DEFAULT 0, checked INTEGER DEFAULT 0,
          report TEXT DEFAULT '', results TEXT DEFAULT '[]', rev INTEGER DEFAULT 0,
          UNIQUE(uid,name));
        CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY AUTOINCREMENT,uid INTEGER,data TEXT,mid INTEGER,attempts INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS cache(url TEXT PRIMARY KEY, ts INTEGER, items TEXT);
        CREATE TABLE IF NOT EXISTS members(uid INTEGER PRIMARY KEY, label TEXT, role TEXT);
        CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, sub INTEGER,
          payload TEXT, attempts INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS counters(bucket TEXT PRIMARY KEY, n INTEGER, expires INTEGER);
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, value TEXT);
    """)
    with db:
        # NULL is interactive, zero is immediate, positive values are local morning deadlines.
        if "morning" not in {c[1] for c in db.execute("PRAGMA table_info(deliveries)")}:
            db.execute("ALTER TABLE deliveries ADD COLUMN morning INTEGER")
            db.execute("UPDATE deliveries SET morning=0 WHERE sub IS NOT NULL")
        existing = db.execute("SELECT uid FROM members WHERE role='owner'").fetchone()
        if existing and existing[0] != owner:
            raise ValueError("Owner mismatch")
        if not existing:
            db.execute("INSERT INTO members VALUES (?, 'owner','owner')", (owner,))
            for rule in rules:
                cfg = clean(rule)
                cfg.setdefault("interval", 60)
                cfg.setdefault("sources", [*SITES, "tg"])
                db.execute(
                    "INSERT INTO subs(uid,name,cfg,due) VALUES (?,?,?,?)",
                    (owner, cfg["name"], json.dumps(cfg), now),
                )
            db.execute(
                "INSERT INTO deliveries(uid, payload) SELECT ?,text FROM queue",
                (owner,),
            )
            db.execute("DELETE FROM queue")


def quota(db, key, limit, seconds, now):
    db.execute("DELETE FROM counters WHERE expires<=?", (now,))
    db.execute("INSERT OR IGNORE INTO counters VALUES (?,0,?)", (key, now + seconds))
    return (
        db.execute(
            "UPDATE counters SET n=n+1 WHERE bucket=? AND n<?", (key, limit)
        ).rowcount
        == 1
    )


def settings(db, key):
    row = db.execute("SELECT value FROM settings WHERE k=?", (key,)).fetchone()
    return row and row[0]


def rules_for(db, uid):
    return [
        dict(json.loads(cfg), id=i)
        for i, cfg in db.execute(
            "SELECT id,cfg FROM subs WHERE uid=? ORDER BY id", (uid,)
        )
    ]


def save_rule(db, uid, rule, now, manual=False):
    cfg = clean(rule)
    cfg.setdefault("interval", 60)
    cfg.setdefault("sources", list(SITES))
    active = cfg.get("enabled", True)
    owner = db.execute("SELECT role FROM members WHERE uid=?", (uid,)).fetchone()
    if not owner or owner[0] not in ("owner", "member"):
        raise ValueError("Доступ закрито.")
    is_owner = owner[0] == "owner"
    allowed = set(LABELS) | ({"tg"} if is_owner else set())
    if (
        cfg["interval"] not in INTERVALS
        or not cfg["sources"]
        or set(cfg["sources"]) - allowed
    ):
        raise ValueError("Перевір джерела й частоту.")
    old = db.execute(
        "SELECT id,cfg,checked FROM subs WHERE uid=? AND name=?", (uid, cfg["name"])
    ).fetchone()
    if (manual or active) and not available(cfg):
        raise ValueError("Shafa на паузі. Обери OLX або Prom у джерелах.")
    if not old and len(rules_for(db, uid)) >= (24 if is_owner else LIMIT):
        raise ValueError("Досягнуто ліміту пошуків.")
    before = json.loads(old[1]) if old else {}
    changed = any(
        cfg.get(k) != before.get(k) for k in ("any", "require", "sources", "radio")
    )
    preview = manual or (
        active
        and (changed or not before.get("enabled", False) and not (old and old[2]))
    )
    if preview and not quota(db, "run/" + str(uid), 12 if is_owner else 4, 3600, now):
        raise ValueError("Ліміт швидких перевірок. Спробуй через годину.")
    due = (
        now
        if preview or not old or not old[2] or not before.get("enabled", True)
        else old[2] + cfg["interval"] * 60
    )
    if old:
        db.execute(
            "UPDATE subs SET cfg=?,due=?,preview=?,rev=rev+1 WHERE id=? AND uid=?",
            (json.dumps(cfg), due, int(preview), old[0], uid),
        )
        if changed:
            db.execute("UPDATE subs SET results='[]',report='' WHERE id=?", (old[0],))
        if not active or changed:
            db.execute("DELETE FROM deliveries WHERE uid=? AND sub=?", (uid, old[0]))
        return old[0]
    return db.execute(
        "INSERT INTO subs(uid,name,cfg,due,preview) VALUES(?,?,?,?,?)",
        (uid, cfg["name"], json.dumps(cfg), due, int(preview)),
    ).lastrowid


def results_page(report, results, page=0):
    lines = [report, *results[page * 5 : page * 5 + 5]]
    if len(results) > 5:
        lines.append(
            f"Сторінка {page + 1} з {(len(results) + 4) // 5} · далі через /menu → пошук → Результати"
        )
    return "\n\n".join(lines)


async def fetch_page(db, site, url, now, scan):
    entry = db.execute(
        "SELECT items FROM cache WHERE url=? AND ts>?", (url, now - CACHE_TTL)
    ).fetchone()
    if entry:
        return [sites.Item(**data) for data in json.loads(entry[0])]
    with db:
        if not quota(db, "requests", 32, 1800, now):
            raise RuntimeError("quota")
        if site == "shafa" and not quota(db, "renders", 4, 1800, now):
            raise RuntimeError("quota")
    items = await asyncio.wait_for(scan(site, url), timeout=50)
    if not items:
        raise ValueError("unrecognized")
    items = [i for i in items if len(i.url) <= 360]
    if not items:
        raise ValueError("invalid link length")
    with db:
        db.execute("DELETE FROM cache WHERE ts<=?", (now - 7 * 86400,))
        db.execute(
            "INSERT OR REPLACE INTO cache VALUES(?,?,?)",
            (url, now, json.dumps([asdict(i) for i in items[:100]])),
        )
        db.execute(
            "DELETE FROM cache WHERE rowid IN (SELECT rowid FROM cache ORDER BY ts DESC, rowid DESC LIMIT -1 OFFSET 256)"
        )
    return items[:100]


def record(db, owner, row, pages_done, now):
    sid, uid, raw, preview, rev = row
    cfg = json.loads(raw)
    if not db.execute(
        "SELECT 1 FROM subs WHERE id=? AND uid=? AND rev=?", (sid, uid, rev)
    ).fetchone():
        return
    key = cfg["name"] if uid == owner else f"guest/{uid}/{sid}"
    results, statuses = {}, [cfg["name"] + " · сайти"]
    if not available(cfg):
        statuses.append("Shafa на паузі. Обери OLX або Prom у джерелах.")
    fallback, prices, alerts = {}, {}, {}

    def queue(text):
        db.execute(
            "INSERT INTO deliveries(uid,sub,payload,morning) VALUES(?,?,?,?)",
            (uid, sid, text, None if preview else monitor.digest_due(now)),
        )

    for site, label in SITES.items():
        jobs = [(url, items) for (s, url), items in pages_done.items() if s == site]
        if not jobs:
            continue
        hits = set()
        failures = 0
        for url, items in jobs:
            if items is None:
                failures += 1
                cached = db.execute(
                    "SELECT ts,items FROM cache WHERE url=? AND ts>?",
                    (url, now - 7 * 86400),
                ).fetchone()
                if cached:
                    at = time.strftime("%d.%m %H:%M UTC", time.gmtime(cached[0]))
                    for data in json.loads(cached[1]):
                        item = sites.Item(**data)
                        if monitor.matches(cfg, item.title):
                            fallback[item.key] = (
                                "🕓 Збережено "
                                + at
                                + "\n"
                                + monitor.alert(cfg, item, stale=True)
                            )
                continue
            ready = db.execute(
                "SELECT 1 FROM initialized WHERE rule=? AND url=?", (key, url)
            ).fetchone()
            for item in items:
                if item.key in hits or not monitor.matches(cfg, item.title):
                    continue
                hits.add(item.key)
                old = db.execute(
                    "SELECT price FROM seen WHERE rule=? AND k=?", (key, item.key)
                ).fetchone()
                drop, tracked = monitor.price_change(cfg, item, old)
                if not preview and ready and (not old or drop):
                    message = monitor.alert(cfg, item, drop)
                    if drop:
                        message = message.replace(
                            "\n", f" · було {old[0]:,} ₴".replace(",", " ") + "\n", 1
                        )
                    alerts[item.key] = message
                prices[item.key] = item.price if tracked is not None else None
                db.execute(
                    "INSERT OR REPLACE INTO seen VALUES(?,?,?)",
                    (key, item.key, tracked),
                )
                results[item.key] = monitor.alert(cfg, item)
            db.execute("INSERT OR IGNORE INTO initialized VALUES (?,?)", (key, url))
        status = (
            f"{label} · {len(hits)}"
            if failures < len(jobs)
            else f"{label} · недоступно"
        )
        if failures and failures < len(jobs):
            status += " · часткова перевірка"
        statuses.append(("🟠 " if failures else "🟢 ") + status)
    stale = [v for k, v in fallback.items() if k not in results]
    if stale:
        statuses.append(
            f"🕓 З попередніх перевірок · {len(stale)}. Актуальність невідома."
        )
    if any(items is None for items in pages_done.values()):
        retry = (
            "Повторю за розкладом." if cfg.get("enabled", True) else "Спробуй пізніше."
        )
        statuses.append("Можуть бути пропуски. " + retry)
    report = "\n".join(statuses)
    if pages_done:
        tag = "failed/" + str(sid)
        count = int(settings(db, tag) or 0)
        if any(items is None for items in pages_done.values()):
            if count == 2 and not preview:
                queue("Три неповні перевірки поспіль\n" + report)
            db.execute(
                "INSERT OR REPLACE INTO settings VALUES(?,?)", (tag, str(count + 1))
            )
        else:
            if count >= 3 and not preview:
                queue("Перевірки відновлено · " + cfg["name"])
            db.execute("DELETE FROM settings WHERE k=?", (tag,))
    budget = cfg.get("budget_uah")
    order = sorted(
        results,
        key=lambda k: (
            not results[k].startswith(monitor.PIN),
            not (budget and prices[k] and prices[k] <= budget),
        ),
    )
    for key in order:
        if key in alerts:
            queue(alerts[key])
    matches = [results[k] for k in order] + stale
    if len(matches) > 120:
        report += "\nПоказую перші 120 збігів."
        matches = matches[:120]
    if preview and pages_done:
        queue(results_page(report, matches))
    due = (
        now - ((now - 17 * 60) % 1800) + cfg["interval"] * 60
        if now > 1800
        else now + cfg["interval"] * 60
    )
    db.execute(
        "UPDATE subs SET checked=?,due=?,preview=0,report=?,results=? WHERE id=?",
        (now, due, report, json.dumps(matches), sid),
    )


async def cycle(db, owner, now=None, scan=sites.scan):
    now = int(time.time()) if now is None else now
    shared = {}
    rows = db.execute(
        "SELECT id,uid,cfg,preview,rev FROM subs WHERE due<=? ORDER BY uid=? DESC,due,id",
        (now, owner),
    ).fetchall()
    for row in rows:
        if settings(db, "stop"):
            break
        cfg = json.loads(row[2])
        if not cfg.get("enabled", True) and not row[3]:
            continue
        done = {}
        for job in pages(cfg):
            if settings(db, "stop"):
                return
            if job not in shared:
                try:
                    shared[job] = await fetch_page(db, *job, now, scan)
                    print("scan", job[0], len(shared[job]))
                except Exception as exc:
                    shared[job] = None
                    print("scan", job[0], type(exc).__name__)
            done[job] = shared[job]
        if not settings(db, "stop"):
            with db:
                record(db, owner, row, done, now)
