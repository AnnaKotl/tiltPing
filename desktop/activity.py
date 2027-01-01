"""Local listing state. Chat observations never leave SQLite TEMP storage."""

from desktop import marks


def setup(db):
    for prefix in ("", "tg_"):
        storage = "TEMP" if prefix else ""
        fk = "" if prefix else "REFERENCES watches ON DELETE CASCADE"
        db.executescript(f"""
            CREATE {storage} TABLE IF NOT EXISTS {prefix}observations(
                watch INTEGER {fk}, key TEXT, first_seen INTEGER, first_price INTEGER,
                priced_at INTEGER, unread INTEGER DEFAULT 0, PRIMARY KEY(watch,key));
            CREATE INDEX IF NOT EXISTS {prefix}pending ON {prefix}observations(watch) WHERE unread=1;
        """)
        table = prefix + "observations"
        if "first_currency" not in {r[1] for r in db.execute(f"PRAGMA table_info({table})")}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN first_currency TEXT NOT NULL DEFAULT 'UAH'")
    db.executescript("""
        CREATE TEMP TRIGGER clear_observations AFTER DELETE ON main.watches BEGIN
            DELETE FROM tg_observations WHERE watch=old.id;
        END;
        CREATE TEMP VIEW all_observations AS SELECT * FROM observations
            UNION ALL SELECT * FROM tg_observations;
    """)
    # An installed copy may have only a last-seen timestamp. Don't invent an earlier one.
    with db:
        db.execute("""INSERT OR IGNORE INTO observations(watch,key)
                      SELECT watch,key FROM listings UNION SELECT watch,key FROM events""")


def observe(db, ident, key, now, price, changed, cc):
    table = "tg_observations" if key.startswith("tg/") else "observations"
    unread = int(bool(changed and not marks.silent(db, ident, key)))
    db.execute(
        f"""INSERT INTO {table} VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(watch,key) DO UPDATE SET
                       first_currency=CASE WHEN first_price IS NULL THEN excluded.first_currency ELSE first_currency END,
                       first_price=coalesce(first_price,excluded.first_price),
                       priced_at=coalesce(priced_at,excluded.priced_at),
                       unread=max(unread,excluded.unread)""",
        (ident, key, now, price, now if price else None, unread, cc),
    )


def read(db, ident, key=None):
    with db:
        for table in ("observations", "tg_observations"):
            db.execute(
                f"UPDATE {table} SET unread=0 WHERE watch=? AND unread=1 AND (? IS NULL OR key=?)",
                (ident, key, key),
            )
