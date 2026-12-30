import html
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFontDatabase,
    QKeySequence,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
)

import monitor
from desktop import core, marks
from desktop.i18n import t
from desktop.ui import accent
from sites import Item


def stamp(ts):
    when = datetime.fromtimestamp(ts)
    return when.strftime("%H:%M" if when.date() == datetime.now().date() else "%d.%m %H:%M")


PRICE = Qt.UserRole + 2


class PriceDelegate(QStyledItemDelegate):
    """Keep the full transition in accessible text even at narrow widths."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        amount, previous, good, dark, new = index.data(PRICE)
        painter.save()
        rect = opt.rect.adjusted(7, 0, -5, -1)
        painter.setClipRect(rect)
        has_delta = bool(amount and previous and amount != previous)
        font = opt.font
        font.setPixelSize(14)
        font.setBold(True)
        painter.setFont(font)
        ink = QColor("#edf3f8" if dark else "#101e33")
        painter.setPen(QColor(accent(dark)) if good else ink)
        align = Qt.AlignLeft | Qt.AlignVCenter
        painter.drawText(rect.translated(0, -9 if has_delta or new else 0), align, core.price(amount))
        font.setPixelSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#9eafc0" if dark else "#54657a"))
        if has_delta:
            down = previous > amount
            x, y = rect.left() + 5, rect.center().y() + 10
            direction = 1 if down else -1
            color = QColor(
                ("#51dc95" if dark else "#087445") if down else ("#ff8689" if dark else "#b32c37")
            )
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(color, 1.35))
            painter.drawLine(x, y - 5 * direction, x, y + 5 * direction)
            for side in (-1, 1):
                painter.drawLine(x + side * 4, y + direction, x, y + 5 * direction)
            percent = abs(amount - previous) * 100 / previous
            delta = f"{percent:.1f}%" if percent >= 0.1 else "<0.1%"
            painter.drawText(rect.translated(16, 10), align, delta)
            offset = 24 + painter.fontMetrics().horizontalAdvance(delta)
            painter.setPen(QColor("#9eafc0" if dark else "#54657a"))
            painter.drawText(rect.translated(offset, 10), align, core.price(previous))
        elif new:
            painter.drawText(rect.translated(0, 10), align, t("Нове"))
        painter.restore()


class TwoLines(QStyledItemDelegate):
    """Reserve the second line for status, even when the title is long."""

    def sizeHint(self, option, index):
        return QSize(150, 57)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, _, status = index.data().partition("\n")
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        sidebar = not isinstance(opt.widget, QTableWidget)
        pad = 11 if sidebar else 7
        rect = opt.rect.adjusted(pad, 0, -pad, -1)
        painter.setClipRect(rect)
        font = opt.font
        font.setPixelSize(14)
        font.setBold(sidebar)
        painter.setFont(font)
        align = Qt.AlignLeft | Qt.AlignVCenter
        painter.setPen(opt.palette.text().color())
        painter.drawText(
            rect.translated(0, -9 if status else 0),
            align,
            painter.fontMetrics().elidedText(text, Qt.ElideRight, rect.width()),
        )
        if status:
            font.setBold(False)
            font.setPixelSize(12)
            painter.setFont(font)
            dark = opt.palette.text().color().lightness() > 128
            painter.setPen(QColor("#a1b1c1" if dark else "#54657a"))
            painter.drawText(
                rect.translated(0, 10),
                align,
                painter.fontMetrics().elidedText(status, Qt.ElideRight, rect.width()),
            )
        painter.restore()


class Results(QTableWidget):
    def __init__(self):
        super().__init__(0, 4)
        self.setAccessibleName(t("Оголошення"))
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(58)
        self.setItemDelegateForColumn(1, PriceDelegate(self))
        self.setItemDelegateForColumn(0, TwoLines(self))
        self.setColumnWidth(1, 165)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.setColumnWidth(2, 86)
        self.setColumnWidth(3, 121)
        self.cellActivated.connect(self.open_link)

    def display(self, rows, cfg, changes, dark):
        selected = self.currentItem()
        keep = selected.data(Qt.UserRole) if selected else None
        self.blockSignals(True)
        self.clearContents()
        self.setRowCount(len(rows))
        self.setHorizontalHeaderLabels(
            [t("Оголошення"), t("Ціна"), t("Джерело"), t("Зміна") if changes else t("Останній збіг")]
        )
        index = 0
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        mono.setPixelSize(13)
        for i, row in enumerate(rows):
            item = Item(row["key"], row["title"], row["price"], row["url"])
            site = item.key.split("/")[0]
            prefix = (
                (core.price(row["previous"]) + " → " if row["previous"] else t("Нове · "))
                if changes or row["previous"]
                else ""
            )
            notes = item.title if site == "tg" else " · ".join(core.notes(cfg, item))
            budget = cfg["budget_uah"]
            good = (
                budget
                and item.price
                and item.price <= budget
                and not monitor.group_price(cfg, item.title)
            )
            if row["previous"] and notes:
                notes = "   ·   ".join(filter(None, (prefix + core.price(item.price), notes)))
            flags = {k: bool(row["silenced" if k == "muted" else k]) for k in marks.FLAGS}
            muted = row["repeat"] or flags["muted"] or flags["ignored"] or flags["closed"]
            tags = []
            if row["repeat"]:
                tags.append(t("Можливий повтор"))
            for name, title in zip(
                marks.FLAGS,
                [
                    t("Відстежую"),
                    t("Обране"),
                    t("Є контакт"),
                    t("Не цікаво"),
                    t("Закрито"),
                    t("Без сповіщень"),
                ],
            ):
                if flags[name]:
                    tags.append(title)
            data = (site, item.url, row["stamp"] if changes else None, row["key"])
            if keep == data:
                index = i
            values = (
                " ".join(item.title.split()) + ("\n" + "  ·  ".join(tags) if tags else ""),
                prefix + core.price(item.price),
                core.SOURCES[site],
                stamp(row["stamp"]),
            )
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.UserRole, data)
                cell.setData(Qt.UserRole + 3, flags)
                if col == 0 and muted:
                    cell.setForeground(QColor("#98aabb" if dark else "#5d6b7d"))
                cell.setData(Qt.UserRole + 1, notes)
                cell.setToolTip(
                    "<p>" + html.escape(item.title[:300]) + "</p>" + html.escape(" · ".join(tags))
                )
                if col == 1:
                    cell.setData(
                        PRICE,
                        (
                            item.price,
                            row["previous"],
                            bool(good and not muted),
                            dark,
                            changes and not row["previous"],
                        ),
                    )
                    cell.setToolTip(value)
                if col in (2, 3):
                    cell.setForeground(QColor("#a7b8c9" if dark else "#58687c"))
                    font = mono if col == 3 else cell.font()
                    font.setPixelSize(12)
                    cell.setFont(font)
                self.setItem(i, col, cell)
        if rows:
            self.setCurrentCell(index, 0)
        self.blockSignals(False)

    def key(self):
        if cell := self.currentItem():
            return cell.data(Qt.UserRole)[3]

    def select_key(self, key):
        for i in range(self.rowCount()):
            if self.item(i, 0).data(Qt.UserRole)[3] == key:
                self.setCurrentCell(i, 0)
                return

    def url(self):
        cell = self.currentItem()
        if cell:
            site, url, *_ = cell.data(Qt.UserRole)
            if core.valid_link(site, url):
                return url

    def open_link(self):
        if url := self.url():
            QDesktopServices.openUrl(QUrl(url))

    def copy_url(self):
        if url := self.url():
            QApplication.clipboard().setText(url)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            self.copy_url()
        else:
            super().keyPressEvent(event)
