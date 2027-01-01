"""Read-only projections. Only the persistent marketplace tables can be exported."""

import csv
from datetime import UTC, datetime

import monitor
from desktop import core, marks
from desktop.i18n import t

SORTS = ("title", "price", "source", "stamp", "marks")


def rows(
    db,
    ident,
    changes,
    limit=None,
    *,
    web_only=False,
    filter_by="all",
    source="",
    price_filter="",
    favorites=False,
    query="",
    count_only=False,
    sort=None,
    descending=False,
    cfg=None,
):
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
    categories = (filter_by,) if isinstance(filter_by, str) else tuple(filter_by)
    if not categories or any(key not in marks.FILTERS for key in categories):
        raise ValueError(filter_by)
    conditions = {
        "active": "NOT (coalesce(ignored,0) OR coalesce(closed,0) OR coalesce(silenced,0))",
        "down": "price<previous",
        "up": "price>previous",
        "all": "1",
        "muted": "silenced",
    }
    category_condition = " OR ".join(f"({conditions.get(key, key)})" for key in categories)
    # Use separate indexes for temporary and persistent records.
    branches = []
    for prefix in [""] if web_only else ["", "tg_"]:
        name = prefix + "marks"
        branches.append(f"""
          SELECT m.*,coalesce(o.unread,0) AS unread,
            EXISTS(SELECT 1 FROM {name} s WHERE s.watch=m.watch AND s.signature=m.signature
                    AND s.rowid<m.rowid) AS repeat,
            EXISTS(SELECT 1 FROM {name} s WHERE s.watch=m.watch AND s.signature=m.signature
                    AND s.muted) AS silenced
            FROM {name} m LEFT JOIN {prefix}observations o USING(watch,key) WHERE m.watch=:watch""")
    conditions = [category_condition]
    params = {"watch": ident, "limit": limit, "source": source}
    if query.strip():
        conditions.append("instr(desktop_word_key(title),:query)>0")
        params["query"] = monitor.norm(query.strip())
    if source:
        conditions.append("substr(key,1,instr(key,'/')-1)=:source")
    if favorites:
        conditions.append("favorite=1")
    low, high = core.budget_bounds(cfg or {})
    params.update(low=low, high=high, radio=bool(cfg and monitor.radio_search(cfg)))
    valid = "price>0 AND desktop_comparable(title,:radio)"
    inside = f"{valid} AND (:low IS NULL OR price>=:low) AND (:high IS NULL OR price<=:high)"
    if (cfg or {}).get("strict_budget") and (low or high):
        conditions.append(inside)
    if price_filter:
        conditions.append(
            {
                "within": inside + " AND (:low IS NOT NULL OR :high IS NOT NULL)",
                "below": valid + " AND price<:low",
                "above": valid + " AND price>:high",
                "unknown": f"NOT (coalesce({valid},0))",
            }[price_filter]
        )
    order = "stamp DESC,id DESC" if changes else "watching DESC,stamp DESC,key DESC"
    if sort is not None:
        column = {
            "title": "desktop_word_key(title)",
            "price": "price",
            "source": "substr(key,1,instr(key,'/')-1)",
            "stamp": "stamp",
            "marks": "(coalesce(watching,0)*32+coalesce(favorite,0)*16+coalesce(contact,0)*8"
            "+coalesce(ignored,0)*4+coalesce(closed,0)*2+coalesce(silenced,0))",
        }[sort]
        direction = "DESC" if descending else "ASC"
        empty = "price IS NULL OR price<=0, " if sort == "price" else ""
        order = f"{empty}{column} {direction}, {order}"
    sql = f"""WITH data AS ({sql}), flags AS ({" UNION ALL ".join(branches)})
            SELECT * FROM data LEFT JOIN flags USING(watch,key)
            WHERE {" AND ".join(f"({c})" for c in conditions)}"""
    if count_only:
        return db.execute("SELECT count(*) FROM (" + sql + ")", params).fetchone()[0]
    sql += f" ORDER BY {order}"
    if limit:
        sql += " LIMIT :limit"
    return db.execute(sql, params)


def analysis(db, ident, cfg):
    prices = sorted(
        r["price"]
        for r in db.execute(
            "SELECT price,title FROM all_listings WHERE watch=? AND price>0", (ident,)
        )
        if not monitor.group_price(cfg, r["title"])
    )
    if not prices:
        return t("Поки немає однозначних цін.")
    n = len(prices)
    mid = (prices[(n - 1) // 2] + prices[n // 2]) / 2
    median = core.price(int(mid) if mid.is_integer() else mid)
    parts = [t("Мінімум") + "  " + core.price(prices[0]), t("Медіана") + "  " + median]
    if any(core.budget_bounds(cfg)):
        count = sum(core.budget_status(cfg, p) == "within" for p in prices)
        parts.append(t("У бюджеті") + f"  {count} / {n}")
    else:
        parts.append(t("Цін") + "  " + str(n))
    return "      ".join(parts)


def safe_title(text):
    text = " ".join(text.split())
    return (
        "'" + text
        if text.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠", "\ufeff"))
        else text
    )


def export_csv(stream, db, ident, changes, filter_by="all", **view):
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
    for row in rows(db, ident, changes, web_only=True, filter_by=filter_by, **view):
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
