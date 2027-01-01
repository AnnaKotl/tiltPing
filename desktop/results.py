from datetime import datetime

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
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
from desktop.ui import accent, hide_hint, show_hint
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
        amount, previous, budget_state, dark, new = index.data(PRICE)
        painter.save()
        rect = opt.rect.adjusted(7, 0, -5, -1)
        painter.setClipRect(rect)
        has_delta = bool(amount and previous and amount != previous)
        font = opt.font
        font.setPixelSize(14)
        font.setBold(True)
        painter.setFont(font)
        ink = QColor("#edf3f8" if dark else "#101e33")
        budget_ink = {
            "within": accent(dark),
            "below": "#f2c07b" if dark else "#8a4b10",
            "above": "#9eafc0" if dark else "#54657a",
        }
        painter.setPen(QColor(budget_ink[budget_state]) if budget_state in budget_ink else ink)
        if budget_state == "above":
            font.setBold(False)
            painter.setFont(font)
        align = Qt.AlignLeft | Qt.AlignVCenter
        painter.drawText(
            rect.translated(0, -9 if has_delta or new else 0), align, core.price(amount)
        )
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


SOURCE_COLORS = {
    "olx": ("#ffb177", "#914014"),
    "prom": ("#c6a4ff", "#62339f"),
    "tg": ("#94d4ff", "#215b82"),
}
BUDGET_TEXT = {
    "within": "У бюджеті",
    "below": "Нижче бюджету",
    "above": "Вище бюджету",
}


class Results(QTableWidget):
    HINT_DELAY_MS = 450

    def __init__(self):
        super().__init__(0, 5)
        self.hover_cell = None
        self.hint_timer = QTimer(self)
        self.hint_timer.setSingleShot(True)
        self.hint_timer.setTimerType(Qt.PreciseTimer)
        self.hint_timer.setInterval(self.HINT_DELAY_MS)
        self.hint_timer.timeout.connect(self.show_cell_hint)
        self.setMouseTracking(True)
        self.setAccessibleName(t("Оголошення"))
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(58)
        self.setItemDelegateForColumn(1, PriceDelegate(self))
        self.setItemDelegateForColumn(0, TwoLines(self))
        self.setColumnWidth(1, 143)
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.setColumnWidth(2, 81)
        self.setColumnWidth(3, 108)
        self.setColumnWidth(4, 88)
        self.cellActivated.connect(self.open_link)

    def display(self, rows, cfg, changes, dark):
        self.clear_cell_hint()
        selected = self.currentItem()
        keep = selected.data(Qt.UserRole) if selected else None
        self.blockSignals(True)
        self.clearContents()
        self.setRowCount(len(rows))
        self.setHorizontalHeaderLabels(
            [
                t("Оголошення"),
                t("Ціна"),
                t("Джерело"),
                t("Зміна") if changes else t("Останній збіг"),
                t("Позначки"),
            ]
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
            budget_state = core.budget_status(
                cfg, item.price, not monitor.group_price(cfg, item.title)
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
                " ".join(item.title.split()),
                prefix + core.price(item.price),
                core.SOURCES[site],
                stamp(row["stamp"]),
                " · ".join(tags),
            )
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.UserRole, data)
                cell.setData(Qt.UserRole + 3, flags)
                if col == 0 and muted:
                    cell.setForeground(QColor("#98aabb" if dark else "#5d6b7d"))
                cell.setData(Qt.UserRole + 1, notes)
                if col == 0:
                    cell.setToolTip(values[0])
                if col == 1:
                    cell.setData(
                        PRICE,
                        (
                            item.price,
                            row["previous"],
                            budget_state if not muted else "",
                            dark,
                            changes and not row["previous"],
                        ),
                    )
                    budget = t(BUDGET_TEXT[budget_state]) if budget_state in BUDGET_TEXT else ""
                    cell.setToolTip(" · ".join(filter(None, (value, budget))))
                    cell.setData(Qt.AccessibleTextRole, cell.toolTip())
                if col in (2, 3, 4):
                    color = (
                        SOURCE_COLORS[site][not dark]
                        if col == 2
                        else ("#a7b8c9" if dark else "#58687c")
                    )
                    cell.setForeground(QColor(color))
                    font = mono if col == 3 else cell.font()
                    font.setPixelSize(12)
                    cell.setFont(font)
                if col == 4:
                    cell.setToolTip(" · ".join(tags))
                self.setItem(i, col, cell)
        if rows:
            self.setCurrentCell(index, 0)
        self.blockSignals(False)

    def clear_cell_hint(self):
        self.hover_cell = None
        self.hint_timer.stop()
        hide_hint(self.viewport())

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        cell = self.itemAt(event.position().toPoint())
        if cell is self.hover_cell:
            return
        self.clear_cell_hint()
        if cell and cell.toolTip():
            self.hover_cell = cell
            self.hint_timer.start()

    def show_cell_hint(self):
        if self.hover_cell is not None and self.isVisible() and self.window().isActiveWindow():
            viewport = self.viewport()
            area = self.visualItemRect(self.hover_cell).intersected(viewport.rect())
            if not area.isEmpty():
                show_hint(viewport, self.hover_cell.toolTip(), area)

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            return True
        if event.type() in (QEvent.Leave, QEvent.Hide, QEvent.MouseButtonPress):
            self.clear_cell_hint()
        return super().viewportEvent(event)

    def scrollContentsBy(self, dx, dy):
        self.clear_cell_hint()
        super().scrollContentsBy(dx, dy)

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
