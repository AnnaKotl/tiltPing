"""Price details from local observations. No additional requests to sellers."""

from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
)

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
    latest = db.execute(
        "SELECT * FROM all_listings WHERE watch=? AND key=?", args
    ).fetchone()
    prefix = "tg_" if key.startswith("tg/") else ""
    changes = db.execute(
        f"""SELECT price,previous,stamp,currency FROM {prefix}events
                          WHERE watch=? AND key=? ORDER BY stamp DESC,rowid DESC""",
        args,
    )
    rows = [(r["stamp"], r["price"], r["previous"], r["currency"]) for r in changes]
    if observation and observation["priced_at"]:
        first = (observation["priced_at"], observation["first_price"])
        if not any(row[:2] == first for row in rows):
            rows.append((*first, None, observation["first_currency"]))
            rows.sort(key=lambda r: r[0], reverse=True)
    return observation, latest, rows


class HistoryPrice(QStyledItemDelegate):
    """Keep the signed difference secondary. The full text remains accessible."""

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(1)
        return size

    def paint(self, painter, option, index):
        row = index.data(Qt.UserRole)
        if not row:
            return super().paint(painter, option, index)
        date, transition, delta = row
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        rect = opt.rect.adjusted(10, 0, -10, 0)
        align = Qt.AlignLeft | Qt.AlignVCenter
        ink = opt.palette.text().color()
        muted = QColor("#9aaabc" if ink.lightness() > 128 else "#58687c")
        font = opt.font
        font.setPixelSize(12)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(muted)
        painter.drawText(rect, align, date)
        rect.adjust(painter.fontMetrics().horizontalAdvance("00.00.0000  00:00") + 16, 0, 0, 0)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(ink)
        width = painter.fontMetrics().horizontalAdvance(transition)
        painter.drawText(rect, align, transition if width <= rect.width() else "…")
        rect.adjust(width + 6, 0, 0, 0)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(muted)
        if delta and painter.fontMetrics().horizontalAdvance(delta) <= rect.width():
            painter.drawText(rect, align, delta)
        painter.restore()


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
            cc = latest["currency"]
            box.addWidget(label(core.price(latest["price"], cc), "heading"))
            if latest["price"] and cc != "UAH":
                box.addWidget(label(parent.db.rates.hint(latest["price"], cc), "muted"))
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
        self.changes.setItemDelegate(HistoryPrice(self.changes))
        for stamp, price, previous, cc in rows:
            date = timestamp(stamp)
            before = f"{previous:,}".replace(",", " ") + " → " if previous else ""
            transition = before + core.price(price, cc)
            delta = core.price_delta(previous, price, cc)
            text = f"{date}   {transition} {delta}".rstrip()
            item = QListWidgetItem(text)
            item.setToolTip(text)
            item.setData(Qt.UserRole, (date, transition, delta))
            self.changes.addItem(item)
        if not rows:
            self.changes.addItem(t("Немає записаних змін ціни"))
        box.addWidget(self.changes, 1)
        if site == "tg":
            box.addWidget(
                label(t("Історія чату доступна до виходу з Telegram."), "muted")
            )
        url = parent.table.url()
        show = button(
            t("Відкрити оголошення ↗"),
            lambda: QDesktopServices.openUrl(QUrl(url)),
            "primary",
        )
        show.setEnabled(bool(url))
        box.addLayout(line(button(t("Закрити"), self.accept), None, show))
