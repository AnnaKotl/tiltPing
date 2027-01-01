"""Price details from local observations. No additional requests to sellers."""

from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QListWidget, QVBoxLayout

from desktop import core
from desktop.i18n import t
from desktop.ui import button, label, line


def timestamp(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y  %H:%M") if ts else "—"


def timeline(db, ident, key):
    args = (ident, key)
    observation = db.execute(
        "SELECT * FROM all_observations WHERE watch=? AND key=?", args
    ).fetchone()
    latest = db.execute("SELECT * FROM all_listings WHERE watch=? AND key=?", args).fetchone()
    prefix = "tg_" if key.startswith("tg/") else ""
    changes = db.execute(
        f"""SELECT price,previous,stamp FROM {prefix}events
                          WHERE watch=? AND key=? ORDER BY stamp DESC,rowid DESC""",
        args,
    )
    rows = [(r["stamp"], r["price"], r["previous"]) for r in changes]
    if observation and observation["priced_at"]:
        first = (observation["priced_at"], observation["first_price"])
        if not any(row[:2] == first for row in rows):
            rows.append((*first, None))
            rows.sort(key=lambda r: r[0], reverse=True)
    return observation, latest, rows


class Listing(QDialog):
    def __init__(self, parent, ident, key):
        super().__init__(parent)
        self.setWindowTitle(t("Деталі оголошення"))
        self.resize(495, 475)
        self.setMinimumWidth(430)
        box = QVBoxLayout(self)
        box.setContentsMargins(23, 23, 23, 23)
        box.setSpacing(12)
        observation, latest, rows = timeline(parent.db, ident, key)
        site = key.partition("/")[0]
        box.addWidget(label(core.SOURCES[site], "muted"))
        cell = parent.table.item(parent.table.currentRow(), 0)
        title = label(latest["title"] if latest else cell.text(), "section")
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(title)
        if latest:
            box.addWidget(label(core.price(latest["price"]), "heading"))
        box.addLayout(
            line(
                label(t("Вперше знайдено"), "muted"),
                None,
                label(timestamp(observation["first_seen"] if observation else None)),
            )
        )
        box.addLayout(
            line(
                label(t("Останній збіг"), "muted"),
                None,
                label(timestamp(latest["seen"] if latest else None)),
            )
        )
        box.addWidget(label(t("Історія ціни"), "section"))
        self.changes = QListWidget()
        self.changes.setAccessibleName(t("Історія ціни"))
        for stamp, price, previous in rows:
            before = (core.price(previous) + " → ") if previous else ""
            self.changes.addItem(timestamp(stamp) + "     " + before + core.price(price))
        if not rows:
            self.changes.addItem(t("Немає записаних змін ціни"))
        box.addWidget(self.changes, 1)
        if site == "tg":
            box.addWidget(label(t("Історія чату доступна до виходу з Telegram."), "muted"))
        url = parent.table.url()
        show = button(
            t("Відкрити оголошення ↗"), lambda: QDesktopServices.openUrl(QUrl(url)), "primary"
        )
        show.setEnabled(bool(url))
        box.addLayout(line(button(t("Закрити"), self.accept), None, show))
