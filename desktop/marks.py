"""Per-search actions. A Telegram key must never enter the persistent tables."""

import unicodedata
from hashlib import sha256

FLAGS = ("watching", "favorite", "contact", "ignored", "closed", "muted")
FILTERS = ("active", "all", "unread", *FLAGS, "repeat", "down", "up")


def table(key):
    return "tg_marks" if key.startswith("tg/") else "marks"


def setup(db):
    for prefix in ("", "tg_"):
        temp = "TEMP" if prefix else ""
        fk = "" if prefix else "REFERENCES watches ON DELETE CASCADE"
        db.executescript(f"""
          CREATE {temp} TABLE IF NOT EXISTS {prefix}marks(
             watch INTEGER {fk}, key TEXT, signature TEXT NOT NULL,
             watching INTEGER DEFAULT 0,favorite INTEGER DEFAULT 0,contact INTEGER DEFAULT 0,
             ignored INTEGER DEFAULT 0,closed INTEGER DEFAULT 0,muted INTEGER DEFAULT 0,
             PRIMARY KEY(watch,key));
          CREATE INDEX IF NOT EXISTS {prefix}by_signature ON {prefix}marks(watch,signature);
          CREATE INDEX IF NOT EXISTS {prefix}by_muted ON {prefix}marks(watch,signature) WHERE muted;
          """)
    db.executescript("""
        CREATE TEMP TRIGGER delete_marks AFTER DELETE ON main.watches BEGIN
            DELETE FROM tg_marks WHERE watch=old.id;
        END;
        """)
    # v0.6.1 can have history for keys no longer in the current results.
    with db:
        missing = db.execute("""
            SELECT l.watch,l.key,l.title FROM listings l LEFT JOIN marks m USING(watch,key)
              WHERE m.key IS NULL ORDER BY l.seen,l.key
        """).fetchall()
        for row in missing:
            remember(db, row["watch"], row["key"], row["title"])
        orphaned = db.execute("""
            SELECT e.watch,e.key,e.title,MAX(e.id) FROM events e
              LEFT JOIN marks m USING(watch,key) WHERE m.key IS NULL GROUP BY e.watch,e.key
        """).fetchall()
        for row in orphaned:
            remember(db, row["watch"], row["key"], row["title"])


def remember(db, ident, key, title):
    source = key.rpartition("/")[0] if key.startswith("tg/") else key.partition("/")[0]
    normalized = " ".join(unicodedata.normalize("NFC", title).casefold().split())
    signature = sha256((source + "\0" + normalized).encode()).hexdigest()
    db.execute(
        f"""INSERT INTO {table(key)}(watch,key,signature) VALUES(?,?,?)
       ON CONFLICT(watch,key) DO UPDATE SET signature=excluded.signature, muted=0
       WHERE signature<>excluded.signature""",
        (ident, key, signature),
    )


def silent(db, ident, key):
    name = table(key)
    return db.execute(
        f"""SELECT ignored OR closed OR EXISTS(
        SELECT 1 FROM {name} s WHERE s.watch=m.watch AND s.signature=m.signature AND s.muted)
        FROM {name} m WHERE watch=? AND key=?""",
        (ident, key),
    ).fetchone()[0]


def toggle(db, ident, key, flag):
    if flag not in FLAGS:
        raise ValueError(flag)
    name = table(key)
    with db:
        if flag == "muted":
            db.execute(
                f"""UPDATE {name} SET muted=? WHERE watch=? AND signature=(
                        SELECT signature FROM {name} WHERE watch=? AND key=?)""",
                (not muted(db, ident, key), ident, ident, key),
            )
            return
        reset = {
            "closed": ",ignored=0,watching=0",
            "ignored": ",closed=0,watching=0",
            "watching": ",ignored=0,closed=0",
        }.get(flag, "")
        db.execute(
            f"UPDATE {name} SET {flag}=1-{flag}{reset} WHERE watch=? AND key=?", (ident, key)
        )


def muted(db, ident, key):
    name = table(key)
    return db.execute(
        f"""SELECT 1 FROM {name} WHERE watch=? AND muted AND signature=(
           SELECT signature FROM {name} WHERE watch=? AND key=?)""",
        (ident, ident, key),
    ).fetchone()


def snapshot(db, ident, key, flag):
    name = table(key)
    fields = ("muted",) if flag == "muted" else ("ignored", "closed", "watching")
    condition = (
        f"signature=(SELECT signature FROM {name} WHERE watch=? AND key=?)"
        if flag == "muted"
        else "key=?"
    )
    args = (ident, ident, key) if flag == "muted" else (ident, key)
    rows = db.execute(
        f"SELECT {','.join(fields)},key,signature FROM {name} WHERE watch=? AND {condition}", args
    )
    return fields, [tuple(row) for row in rows]


def restore(db, ident, key, state):
    fields, rows = state
    updates = ",".join(f"{field}=?" for field in fields if field in FLAGS)
    with db:
        db.executemany(
            f"UPDATE {table(key)} SET {updates} WHERE key=? AND signature=? AND watch=?",
            [(*row, ident) for row in rows],
        )
