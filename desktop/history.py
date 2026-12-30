"""Read-only projections. Only the persistent marketplace tables can be exported."""

import csv
from datetime import UTC, datetime

import monitor
from desktop import core, marks
from desktop.i18n import t


def rows(db, ident, changes, limit=None, *, web_only=False, filter_by="all"):
    if changes:
        table = "events" if web_only else "all_events"
        sql = f"SELECT * FROM {table} WHERE watch=:watch"
    else:
        sources = [""] if web_only else ["", "tg_"]
        sql = " UNION ALL ".join(
            f"""
            SELECT l.*,l.seen AS stamp,
                   (SELECT CASE WHEN e.price=l.price AND l.tracked IS NOT NULL THEN e.previous END FROM {prefix}events e
                    WHERE e.watch=l.watch AND e.key=l.key ORDER BY e.rowid DESC LIMIT 1) AS previous
            FROM {prefix}listings l WHERE l.watch=:watch
            """
            for prefix in sources
        )
    if filter_by not in marks.FILTERS:
        raise ValueError(filter_by)
    conditions = {
        "active": "NOT (coalesce(ignored,0) OR coalesce(closed,0) OR coalesce(silenced,0))",
        "down": "price<previous",
        "up": "price>previous",
        "all": "1",
        "muted": "silenced",
    }
    condition = conditions.get(filter_by, filter_by)
    # Use separate indexes for temporary and persistent records.
    branches = []
    for prefix in [""] if web_only else ["", "tg_"]:
        name = prefix + "marks"
        branches.append(f"""
          SELECT m.*,
            EXISTS(SELECT 1 FROM {name} s WHERE s.watch=m.watch AND s.signature=m.signature
                    AND s.rowid<m.rowid) AS repeat,
            EXISTS(SELECT 1 FROM {name} s WHERE s.watch=m.watch AND s.signature=m.signature
                    AND s.muted) AS silenced
            FROM {name} m WHERE m.watch=:watch""")
    order = "stamp DESC,id DESC" if changes else "watching DESC,stamp DESC,key DESC"
    sql = f"""WITH data AS ({sql}), flags AS ({" UNION ALL ".join(branches)})
            SELECT * FROM data LEFT JOIN flags USING(watch,key)
            WHERE {condition} ORDER BY {order}"""
    if limit:
        sql += " LIMIT :limit"
    return db.execute(sql, {"watch": ident, "limit": limit})


def analysis(db, ident, cfg):
    prices = sorted(
        r["price"]
        for r in db.execute("SELECT price,title FROM all_listings WHERE watch=? AND price>0", (ident,))
        if not monitor.group_price(cfg, r["title"])
    )
    if not prices:
        return t("Поки немає однозначних цін.")
    n = len(prices)
    mid = (prices[(n - 1) // 2] + prices[n // 2]) / 2
    median = core.price(int(mid) if mid.is_integer() else mid)
    parts = [t("Мінімум") + "  " + core.price(prices[0]), t("Медіана") + "  " + median]
    budget = cfg.get("budget_uah")
    if budget:
        parts.append(t("У бюджеті") + "  " + str(sum(p <= budget for p in prices)) + f" / {n}")
    else:
        parts.append(t("Цін") + "  " + str(n))
    return "      ".join(parts)


def safe_title(text):
    text = " ".join(text.split())
    return (
        "'" + text if text.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠", "\ufeff")) else text
    )


def export_csv(stream, db, ident, changes, filter_by="all"):
    writer = csv.writer(stream)
    writer.writerow(
        [
            t("Оголошення"),
            t("Ціна, грн"),
            t("Було, грн"),
            t("Джерело"),
            t("Час зміни" if changes else "Останній збіг") + " (UTC)",
            t("Посилання"),
        ]
    )
    for row in rows(db, ident, changes, web_only=True, filter_by=filter_by):
        site = row["key"].partition("/")[0]
        if site not in core.WEB or not core.valid_link(site, row["url"]):
            continue
        writer.writerow(
            [
                safe_title(row["title"]),
                row["price"],
                row["previous"],
                core.WEB[site],
                datetime.fromtimestamp(row["stamp"], UTC).isoformat(),
                row["url"],
            ]
        )
