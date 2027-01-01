"""Local state and scheduling. The UI thread owns the database."""

from decimal import Decimal
import json
import os
import re
import sqlite3
import sys
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import monitor
import searches
import sites
import subscriptions
from desktop import marks, currency
from desktop.i18n import t
from desktop import activity

WEB = {"olx": "OLX", "prom": "Prom"}
SOURCES = {**WEB, "tg": "Telegram"}


def data_dir():
    if sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    elif sys.platform == "win32":
        root = Path(os.environ["LOCALAPPDATA"])
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return root / "tiltPing Desktop"


def criteria(
    terms,
    require,
    exclude,
    budget,
    sources,
    minutes,
    chats=(),
    chat_alerts=False,
    *,
    minimum_price="",
    strict_budget=False,
):
    words = searches.words(terms)
    if len(words) > 6:
        raise ValueError(t("Для одного пошуку можна вказати до шести основних фраз."))
    if (not sources and not chats) or set(sources) - WEB.keys():
        raise ValueError(t("Вибери сайт або чати Telegram."))
    if not all(re.fullmatch("[0-9a-f]{64}", peer) for peer in chats):
        raise ValueError(t("Заново вибери чати Telegram."))
    minimum = max((monitor.INTERVAL[s] for s in sources), default=180) // 60
    if not minimum <= minutes <= 10080:
        raise ValueError(t("Вибери інтервал від {n} хвилин до тижня.", n=minimum))
    low = searches.budget(minimum_price) if minimum_price.strip() else None
    high = searches.budget(budget) if budget.strip() else None
    if low and high and low > high:
        raise ValueError(t("Мінімальна ціна має бути не більшою за максимальну."))
    rule = {
        "name": words[0],
        "any": words,
        "sources": sources,
        "minutes": minutes,
        "require": searches.words(require) if require.strip() else [],
        "exclude": searches.words(exclude) if exclude.strip() else [],
        "budget_uah": high,
        "minimum_uah": low,
        "strict_budget": bool(strict_budget and (low or high)),
    }
    if chats:
        rule["chats"] = sorted(set(chats))
        rule["chat_alerts"] = bool(chat_alerts)
    if sources and not list(subscriptions.pages(rule)):
        raise ValueError(t("Введи назву товару."))
    return rule


def budget_bounds(cfg):
    return cfg.get("minimum_uah"), cfg.get("budget_uah")


def budget_status(cfg, amount, comparable=True):
    if not amount or not comparable:
        return "unknown"
    low, high = budget_bounds(cfg)
    if low and amount < low:
        return "below"
    if high and amount > high:
        return "above"
    return "within" if low or high else ""


def budget_label(cfg):
    low, high = budget_bounds(cfg)
    if low and high:
        text = t("Від {low} до {high}", low=price(low), high=price(high))
    elif low:
        text = t("Від {low}", low=price(low))
    elif high:
        text = t("До ") + price(high)
    else:
        return ""
    return text + (" · " + t("Строгий бюджет") if cfg.get("strict_budget") else "")


def notification_rules(cfg):
    return cfg.get(
        "notify",
        {"new": True, "drop": True, "enter": False, "within": bool(cfg.get("strict_budget"))},
    )


def should_notify(cfg, item, previous, is_new, rates):
    rules = notification_rules(cfg)
    cc = currency.code(item)
    inside = (
        budget_status(cfg, rates.uah(item.price, cc), not monitor.group_price(cfg, item.title))
        == "within"
    )
    if rules["within"] and any(budget_bounds(cfg)) and not inside:
        return False
    if is_new:
        return rules["new"]
    return bool(
        previous
        and item.price
        and (
            (rules["drop"] and previous > item.price)
            or (
                rules["enter"]
                and inside
                and budget_status(cfg, rates.uah(previous, cc)) in ("below", "above")
            )
        )
    )


def in_budget(cfg, item, rates):
    return (
        not cfg.get("strict_budget")
        or budget_status(
            cfg,
            rates.uah(item.price, currency.code(item)),
            not monitor.group_price(cfg, item.title),
        )
        == "within"
    )


def clear_data(db, *, reset=False):
    """Clear this installation's own SQLite tables in one transaction."""
    with db:
        db.execute("DELETE FROM nbu_rates")
        install_rates(db)
        if reset:
            db.execute("DELETE FROM watches")
        else:
            for table in ("listings", "checks", "ready", "tg_listings", "tg_ready"):
                db.execute(f"DELETE FROM {table}")
            for table in ("observations", "tg_observations"):
                db.execute(f"UPDATE {table} SET unread=0")
            db.execute("UPDATE watches SET rev=rev+1,due=0,checked=0,status=''")


def valid_link(site, url):
    if site == "tg":
        return bool(re.fullmatch(r"https://t\.me/c/[1-9][0-9]{0,18}/[1-9][0-9]{0,10}", url))
    try:
        parts = urlsplit(url)
        return (
            site in WEB
            and parts.scheme == "https"
            and parts.netloc == urlsplit(sites.SITES[site][0]).netloc
            and not parts.query
            and not parts.fragment
            and not re.search(r"[\s\\\x00-\x1f]|\.\.", url)
            and bool(re.fullmatch(sites.SITES[site][-1], parts.path))
        )
    except ValueError:
        return False


class Database(sqlite3.Connection):
    rates: currency.Rates


def install_rates(db):
    db.rates = currency.Rates(db)
    db.create_function("desktop_uah", 2, db.rates.uah)


def database(path):
    db = sqlite3.connect(path, factory=Database)
    db.row_factory = sqlite3.Row
    db.create_function("desktop_word_key", 1, monitor.norm, deterministic=True)
    db.create_function(
        "desktop_comparable",
        2,
        lambda title, radio: not monitor.group_price({"name": "", "radio": radio}, title),
        deterministic=True,
    )
    db.executescript("""
        PRAGMA foreign_keys=ON;
        PRAGMA trusted_schema=OFF;
        PRAGMA secure_delete=ON;
        CREATE TABLE IF NOT EXISTS watches(
          id INTEGER PRIMARY KEY AUTOINCREMENT, cfg TEXT NOT NULL,
          active INTEGER DEFAULT 1, rev INTEGER DEFAULT 0, due INTEGER DEFAULT 0,
          checked INTEGER DEFAULT 0, status TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS checks(
          watch INTEGER REFERENCES watches ON DELETE CASCADE, site TEXT, success INTEGER, attempt INTEGER,
          PRIMARY KEY(watch,site));
        CREATE TABLE IF NOT EXISTS ready(
          watch INTEGER REFERENCES watches ON DELETE CASCADE, url TEXT,
          PRIMARY KEY(watch,url));
        CREATE TABLE IF NOT EXISTS listings(
          watch INTEGER REFERENCES watches ON DELETE CASCADE, key TEXT,
          title TEXT, url TEXT, price INTEGER, tracked INTEGER, seen INTEGER,
          PRIMARY KEY(watch,key));
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, watch INTEGER REFERENCES watches ON DELETE CASCADE,
          key TEXT, title TEXT, url TEXT, price INTEGER, previous INTEGER, stamp INTEGER);
        CREATE INDEX IF NOT EXISTS event_order ON events(watch,id);
        CREATE INDEX IF NOT EXISTS price_history ON events(watch,key,id);
    """)
    from desktop.telegram_scan import setup

    # Legacy Desktop parsed only UAH. Add columns before cloning the TEMP tables.
    with db:
        for table in ("listings", "events"):
            if "currency" not in {r[1] for r in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN currency TEXT NOT NULL DEFAULT 'UAH'")
        if "switched" not in {r[1] for r in db.execute("PRAGMA table_info(events)")}:
            db.execute("ALTER TABLE events ADD COLUMN switched INTEGER NOT NULL DEFAULT 0")
    install_rates(db)
    setup(db)
    marks.setup(db)
    activity.setup(db)
    return db


def save(db, cfg, ident=None):
    allowed = {
        "name",
        "any",
        "require",
        "exclude",
        "sources",
        "minutes",
        "budget_uah",
        "minimum_uah",
        "strict_budget",
        "chats",
        "chat_alerts",
        "notify",
    }
    if set(cfg) - allowed or any(
        not re.fullmatch("[0-9a-f]{64}", token) for token in cfg.get("chats", ())
    ):
        raise ValueError(t("Невідомі параметри пошуку."))
    raw = json.dumps(cfg, ensure_ascii=False)
    with db:
        if ident is None:
            return db.execute("INSERT INTO watches(cfg) VALUES(?)", (raw,)).lastrowid
        old = json.loads(db.execute("SELECT cfg FROM watches WHERE id=?", (ident,)).fetchone()[0])
        if any(old.get(k) != cfg.get(k) for k in ("any", "require", "exclude", "chats")):
            from desktop.telegram_scan import forget

            forget(db, ident)
        if any(old[k] != cfg[k] for k in ("any", "require", "exclude", "sources")):
            db.execute("DELETE FROM checks WHERE watch=?", (ident,))
            db.execute("DELETE FROM ready WHERE watch=?", (ident,))
            db.execute("DELETE FROM listings WHERE watch=?", (ident,))
        db.execute(
            "UPDATE watches SET cfg=?,rev=rev+1,due=0,checked=0,status='' WHERE id=?", (raw, ident)
        )
        return ident


def toggle(db, ident):
    with db:
        db.execute("UPDATE watches SET active=1-active,rev=rev+1,due=0 WHERE id=?", (ident,))


def current(db, token, once):
    # Pausing, editing or resuming changes the revision, including during a manual scan.
    return db.execute(
        "SELECT cfg FROM watches WHERE id=? AND rev=? AND (active=1 OR ?)", (*token, once)
    ).fetchone()


def plan(db, now, manual=()):
    requests = {}
    query = (
        "SELECT * FROM watches ORDER BY due,id"
        if manual
        else "SELECT * FROM watches WHERE active=1 AND due<=? ORDER BY due,id"
    )
    for row in db.execute(query, () if manual else (now,)):
        if (not row["active"] or row["due"] > now) and (row["id"], row["rev"]) not in manual:
            continue
        cfg = json.loads(row["cfg"])
        if not cfg.get("sources"):
            continue
        pages = tuple(dict.fromkeys(subscriptions.pages(cfg)))
        if pages:
            requests[row["id"], row["rev"]] = pages
    return requests


def needs_rates(row, items):
    if not row:
        return False
    cfg = json.loads(row[0])
    return any(currency.code(item) != "UAH" and monitor.matches(cfg, item.title) for item in items)


def observe(db, ident, cfg, item, title, ready, now):
    """Compare like currencies only. FX rates never enter price history."""
    prefix = "tg_" if item.key.startswith("tg/") else ""
    old = db.execute(
        f"SELECT tracked,currency FROM {prefix}listings WHERE watch=? AND key=?",
        (ident, item.key),
    ).fetchone()
    cc = currency.code(item) if item.price or not old else old["currency"]
    same = old if old and old["currency"] == cc else None
    _, tracked = monitor.price_change(cfg, item, same)
    previous = same[0] if same and tracked and item.price and same[0] != item.price else None
    changed = bool(previous or (ready and not old))
    db.execute(
        f"""INSERT OR REPLACE INTO {prefix}listings
            (watch,key,title,url,price,tracked,seen,currency) VALUES(?,?,?,?,?,?,?,?)""",
        (ident, item.key, title, item.url, item.price, tracked, now, cc),
    )
    marks.remember(db, ident, item.key, item.title)
    activity.observe(
        db,
        ident,
        item.key,
        now,
        item.price if tracked else None,
        changed and in_budget(cfg, item, db.rates),
        cc,
    )
    switched = bool(old and old["tracked"] and tracked and not same)
    if changed or switched:
        db.execute(
            f"""INSERT INTO {prefix}events(watch,key,title,url,price,previous,stamp,currency,switched)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
            (ident, item.key, title, item.url, item.price, previous, now, cc, switched),
        )
    notify = changed and should_notify(cfg, item, previous, not old, db.rates)
    return previous, notify and not marks.silent(db, ident, item.key)


def notes(cfg, item):
    if currency.code(item) != "UAH":
        # UAH-specific low-price heuristics must not treat 900 USD as 900 UAH.
        item = sites.Item(item.key, item.title, None, item.url)
    for note in monitor.match_notes(cfg, item):
        if note.startswith("Групове оголошення ·"):
            yield t("Кілька товарів. Уточни ціну в описі.")
        else:
            yield t(note)


def apply(db, token, results, now, *, once=False):
    ident, _rev = token
    row = current(db, token, once)
    if not row:
        return []
    cfg = json.loads(row[0])
    allowed_pages = set(subscriptions.pages(cfg))
    alerts, cards, report = [], {}, []
    with db:
        for (site, url), items in results.items():
            if site not in WEB or (site, url) not in allowed_pages:
                continue
            if items is None:
                report.append(SOURCES[site] + " · недоступно")
                continue
            ready = bool(
                db.execute("SELECT 1 FROM ready WHERE watch=? AND url=?", (ident, url)).fetchone()
            )
            for item in items:
                if (
                    item.key.startswith(site + "/")
                    and (ready or item.key not in cards)
                    and monitor.matches(cfg, item.title)
                    and valid_link(site, item.url)
                ):
                    cards[item.key] = (item, ready)
            db.execute("INSERT OR IGNORE INTO ready VALUES(?,?)", (ident, url))
        for site in cfg["sources"]:
            pages = [
                items
                for (src, url), items in results.items()
                if site == src and (src, url) in allowed_pages
            ]
            if pages:
                success = now if all(batch is not None for batch in pages) else None
                db.execute(
                    """INSERT INTO checks VALUES(?,?,?,?) ON CONFLICT(watch,site)
                    DO UPDATE SET attempt=excluded.attempt,success=coalesce(excluded.success,checks.success)""",
                    (ident, site, success, now),
                )
        for key, (item, ready) in cards.items():
            previous, notify = observe(db, ident, cfg, item, item.title, ready, now)
            if notify:
                alerts.append((item, previous))
        if (
            report
            and db.execute("SELECT 1 FROM listings WHERE watch=? LIMIT 1", (ident,)).fetchone()
        ):
            report.append("Показано й попередні збіги.")
        db.execute(
            "UPDATE watches SET due=?,checked=?,status=? WHERE id=?",
            (now + cfg["minutes"] * 60, now, "   ".join(dict.fromkeys(report)), ident),
        )
    return alerts


def price(amount, cc="UAH"):
    if not amount:
        return t("Ціна невідома")
    unit = t(" грн") if cc == "UAH" else " " + cc
    return f"{amount:,.2f}".replace(",", " ").removesuffix(".00") + unit


def price_delta(previous, current, cc="UAH"):
    if not previous or not current or previous == current:
        return ""
    sign = "−" if current < previous else "+"
    amount = abs(Decimal(str(current)) - Decimal(str(previous)))
    return f"({sign}{price(amount, cc)})"


def summaries(cfg, alerts):
    """Bound message size and isolate seller text from the trusted link."""
    alerts = [
        (item, previous)
        for item, previous in alerts
        if (site := item.key.partition("/")[0]) in WEB
        and site in cfg["sources"]
        and valid_link(site, item.url)
    ]
    if not alerts:
        return
    heading = f"<b>{escape(cfg['name'])}</b> · " + t("оновлень {n}", n=len(alerts))
    text = heading
    for item, previous in alerts:
        cc = currency.code(item)
        cost = (price(previous, cc) + " → " if previous else t("Нове · ")) + price(item.price, cc)
        note = " · ".join(notes(cfg, item))
        title = " ".join(item.title.split())[:160]
        link = f'<a href="{escape(item.url)}">{t("Відкрити на")} {SOURCES[item.key.split("/")[0]]} ↗</a>'
        block = "\n".join(
            filter(
                None, (f"<b>{cost}</b>", f"<code>{escape(title)}</code>", escape(note[:120]), link)
            )
        )
        if len(block) > 3200:
            block = cost + "\n" + escape(title) + t("\nДовге посилання доступне на ПК.")
        if len(text) + len(block) > 3800:
            yield text
            text = heading
        text += "\n\n" + block
    if text != heading:
        yield text
