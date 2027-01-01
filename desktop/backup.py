"""Portable marketplace rules. Never serialize Telegram identifiers or login state."""

import json
from pathlib import Path
import sqlite3

from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtWidgets import QFileDialog, QMessageBox

from desktop import core
from desktop.i18n import t

FIELDS = {
    "name",
    "any",
    "sources",
    "minutes",
    "require",
    "exclude",
    "minimum_uah",
    "budget_uah",
    "strict_budget",
    "notify",
}
LIMIT = 4_000_000


def encode(db):
    rules = []
    for row in db.execute("SELECT cfg FROM watches ORDER BY id"):
        cfg = json.loads(row[0])
        if cfg["sources"]:
            rules.append({k: v for k, v in cfg.items() if k in FIELDS})
    return json.dumps(
        {"format": "tiltPing-1", "searches": rules}, ensure_ascii=False, indent=2
    ).encode()


def decode(payload):
    if len(payload) > LIMIT:
        raise ValueError
    root = json.loads(payload)
    if (
        not isinstance(root, dict)
        or root.get("format") != "tiltPing-1"
        or not isinstance(root.get("searches"), list)
    ):
        raise ValueError
    rules = []
    for data in root["searches"]:
        if not isinstance(data, dict) or data.keys() - FIELDS:
            raise ValueError
        for key in ("any", "require", "exclude", "sources"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
                raise ValueError
        if type(data["minutes"]) is not int or type(data.get("strict_budget", False)) is not bool:
            raise ValueError
        cfg = core.criteria(
            ", ".join(data["any"]),
            ", ".join(data["require"]),
            ", ".join(data["exclude"]),
            str(data.get("budget_uah") or ""),
            list(dict.fromkeys(data["sources"])),
            data["minutes"],
            minimum_price=str(data.get("minimum_uah") or ""),
            strict_budget=data.get("strict_budget", False),
        )
        name = data["name"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 600
            or not name.isprintable()
        ):
            raise ValueError
        cfg["name"] = name
        notify = core.notification_rules(data)
        if (
            not isinstance(notify, dict)
            or set(notify) != set(core.notification_rules({}))
            or not all(type(v) is bool for v in notify.values())
        ):
            raise ValueError
        cfg["notify"] = notify
        rules.append(cfg)
    return rules


def save(parent):
    data = encode(parent.db)
    if not json.loads(data)["searches"]:
        QMessageBox.information(parent, "tiltPing", t("Немає пошуків на сайтах."))
        return
    path, _ = QFileDialog.getSaveFileName(
        parent, t("Зберегти пошуки"), "tiltPing.json", "JSON (*.json)"
    )
    if not path:
        return
    file = QSaveFile(path)
    if (
        not path.lower().endswith(".json")
        or len(data) > LIMIT
        or not file.open(QIODevice.WriteOnly)
        or file.write(data) != len(data)
        or not file.commit()
    ):
        QMessageBox.warning(parent, "tiltPing", t("Не вдалося записати файл."))


def restore(parent):
    from desktop.window import confirm

    path, _ = QFileDialog.getOpenFileName(parent, t("Відновити пошуки"), "", "JSON (*.json)")
    if not path:
        return
    try:
        with Path(path).open("rb") as stream:
            rules = decode(stream.read(LIMIT + 1))
        if not rules:
            raise ValueError
        if not confirm(
            parent,
            t("Додати пошуки · {n}?", n=len(rules)),
            t("Нові пошуки будуть на паузі. Наявні залишаться без змін."),
        ):
            return
        with parent.db:
            parent.db.executemany(
                "INSERT INTO watches(cfg,active) VALUES(?,0)",
                [(json.dumps(cfg, ensure_ascii=False),) for cfg in rules],
            )
        parent.reload()
    except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error):
        QMessageBox.warning(
            parent, "tiltPing", t("Не вдалося відновити пошуки. Перевір файл JSON.")
        )
