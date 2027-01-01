from datetime import datetime

from PySide6.QtCore import Signal, QEvent, QSize, Qt, QTimer, QUrl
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
from desktop.ui import icon, accent, hide_hint, show_hint
from sites import Item


def stamp(ts):
    when = datetime.fromtimestamp(ts)
    return when.strftime("%H:%M" if when.date() == datetime.now().date() else "%d.%m %H:%M")


def relative(ts):
    now, then = datetime.now(), datetime.fromtimestamp(ts)
    minutes = int((now - then).total_seconds() // 60)
    if 0 <= minutes < 60:
        return t("Щойно") if not minutes else t("{n} хв тому", n=minutes)
    if (now.date() - then.date()).days == 1:
        return t("Вчора, {time}", time=then.strftime("%H:%M"))
    return stamp(ts)


def interval(minutes):
    if minutes == 10080:
        return t("7 днів")
    if minutes % 60 == 0:
        return t("{n} год", n=minutes // 60)
    return t("{n} хв", n=minutes)


PRICE = Qt.UserRole + 2


def percent_change(previous, amount):
    percent = abs(amount - previous) * 100 / previous
    return f"{percent:.1f}%" if percent >= 0.1 else "<0.1%"


class PriceDelegate(QStyledItemDelegate):
    """Keep the full transition in accessible text even at narrow widths."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        amount, previous, budget_state, dark, new, cc = index.data(PRICE)
        painter.save()
        rect = opt.rect.adjusted(3, 0, -14, -1)
        painter.setClipRect(rect)
        has_delta = bool(amount and previous and amount != previous)
        price = core.price(amount, cc) if amount else "—"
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
        if not amount:
            font.setBold(False)
            font.setPixelSize(13)
            painter.setFont(font)
            painter.setPen(QColor("#9eafc0" if dark else "#54657a"))
        align = Qt.AlignRight | Qt.AlignVCenter
        # Never clip a leading digit when a user narrows the price column.
        if painter.fontMetrics().horizontalAdvance(price) > rect.width():
            font.setPixelSize(12)
            painter.setFont(font)
            if painter.fontMetrics().horizontalAdvance(price) > rect.width():
                price = "…"
                has_delta = new = False
        painter.drawText(
            rect.translated(0, -9 if has_delta or new else 0),
            align,
            price,
        )
        font.setPixelSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#9eafc0" if dark else "#54657a"))
        if has_delta:
            metrics = painter.fontMetrics()
            old = core.price(previous, cc)
            compact = f"{previous:,}".replace(",", " ")
            percent = f"({percent_change(previous, amount)})"
            # Keep the direction visible even if only one detail fits.
            detail = next(
                (
                    text
                    for text in (f"{percent}  {old}", f"{percent} {compact}", old, percent)
                    if metrics.horizontalAdvance(text) + 14 <= rect.width()
                ),
                "…",
            )
            painter.drawText(rect.translated(0, 10), align, detail)
            down = amount < previous
            color = (
                ("#51dc95" if dark else "#087445") if down else ("#ff8689" if dark else "#b32c37")
            )
            x = rect.right() - metrics.horizontalAdvance(detail) - 9
            y = rect.center().y() + 10
            direction = 1 if down else -1
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(color), 1.35))
            painter.drawLine(x, y - 5 * direction, x, y + 5 * direction)
            for side in (-1, 1):
                painter.drawLine(x + side * 4, y + direction, x, y + 5 * direction)
        elif new:
            painter.drawText(rect.translated(0, 10), align, new)
        painter.restore()


def title_lines(text, metrics, width):
    """Wrap at a word boundary where possible, keeping the row height fixed."""
    if metrics.horizontalAdvance(text) <= width:
        return text, ""
    # Keep whole words together. For an unbroken model code, let Qt choose a
    # safe character boundary (including composed characters and emoji).
    first = ""
    for word in text.split():
        candidate = f"{first} {word}" if first else word
        if metrics.horizontalAdvance(candidate) > width:
            break
        first = candidate
    if not first:
        first = metrics.elidedText(text, Qt.ElideRight, width).removesuffix("…")
        if not first or not text.startswith(first):
            return metrics.elidedText(text, Qt.ElideRight, width), ""
    return first, metrics.elidedText(text[len(first):].lstrip(), Qt.ElideRight, width)


class TwoLines(QStyledItemDelegate):
    """Use the second line for a long listing title or the search metadata."""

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
        unread = index.data(Qt.UserRole + 7)
        dark = opt.palette.text().color().lightness() > 128
        if sidebar and opt.widget.property("compact"):
            if unread:
                painter.setPen(QColor(accent(dark)))
                painter.drawText(opt.rect.adjusted(0, 0, -4, -3), Qt.AlignRight | Qt.AlignTop, "●")
            painter.setPen(opt.palette.text().color())
            painter.drawText(opt.rect, Qt.AlignCenter, text[:2].upper())
            painter.restore()
            return
        pad = 11 if sidebar else 7
        rect = opt.rect.adjusted(pad, 0, -pad, -1)
        painter.setClipRect(rect)
        if unread:
            painter.setPen(QColor(accent(dark)))
            if sidebar:
                painter.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, str(unread))
                rect.adjust(0, 0, -35, 0)
            else:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setBrush(QColor(accent(dark)))
                painter.drawEllipse(rect.left() + 1, rect.center().y() - 3, 6, 6)
        if not sidebar:
            rect.adjust(15, 0, 0, 0)
        font = opt.font
        font.setPixelSize(14)
        font.setBold(sidebar)
        painter.setFont(font)
        align = Qt.AlignLeft | Qt.AlignVCenter
        painter.setPen(opt.palette.text().color())
        if not sidebar:
            text, continuation = title_lines(text, painter.fontMetrics(), rect.width())
            if continuation:
                painter.drawText(rect.translated(0, 9), align, continuation)
                rect.translate(0, -9)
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


class MarkIcons(QStyledItemDelegate):
    def paint(self, painter, option, index):
        if option.rect.width() >= 125:
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        names = [k for k, v in index.data(Qt.UserRole + 3).items() if v]
        if index.data(Qt.UserRole + 5):
            names.append("duplicate")
        color = opt.palette.text().color().name()
        per_line = max(1, (opt.rect.width() - 8) // 19)
        for i, name in enumerate(names):
            icon(name, color).paint(
                painter,
                opt.rect.left() + 5 + i % per_line * 19,
                opt.rect.center().y()
                - 8
                + (i // per_line * 18 - 9 if len(names) > per_line else 0),
                16,
                16,
            )


class Results(QTableWidget):
    copied = Signal()
    opened = Signal()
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
        header.setSectionsMovable(False)
        self.setColumnWidth(2, 81)
        self.setColumnWidth(3, 108)
        self.setColumnWidth(4, 88)
        self.setItemDelegateForColumn(4, MarkIcons(self))
        header.setMinimumSectionSize(70)
        header.viewport().setCursor(Qt.PointingHandCursor)
        self.setWordWrap(False)
        self.cellActivated.connect(self.open_link)

    def display(self, rows, cfg, changes, dark, rates=None):
        self.clear_cell_hint()
        selected = self.currentItem()
        keep = selected.data(Qt.UserRole) if selected else None
        self.blockSignals(True)
        scroll = self.verticalScrollBar().value()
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
            cc = row["currency"]
            item = Item(row["key"], row["title"], row["price"], row["url"])
            conversion = rates.hint(item.price, cc) if rates and cc != "UAH" and item.price else ""
            site = item.key.split("/")[0]
            note = ""
            if changes and not row["previous"]:
                note = t("Зміна валюти") if row["switched"] else t("Нове")
            prefix = note + " · " if note else ""
            if row["previous"]:
                prefix = core.price(row["previous"], cc) + " → "
            notes = (
                item.title
                if site == "tg"
                else " · ".join(core.notes(cfg, Item(item.key, item.title, row["uah"], item.url)))
            )
            budget_state = core.budget_status(
                cfg, row["uah"], not monitor.group_price(cfg, item.title)
            )
            if row["previous"] and notes:
                notes = "   ·   ".join(filter(None, (prefix + core.price(item.price, cc), notes)))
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
                prefix + core.price(item.price, cc),
                core.SOURCES[site],
                relative(row["stamp"]),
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
                    cell.setData(Qt.UserRole + 7, row["unread"])
                    if row["unread"]:
                        cell.setData(Qt.AccessibleTextRole, t("Непереглянуті") + " · " + values[0])
                if col == 1:
                    cell.setData(
                        PRICE,
                        (
                            item.price,
                            row["previous"],
                            budget_state if not muted else "",
                            dark,
                            note,
                            cc,
                        ),
                    )
                    budget = t(BUDGET_TEXT[budget_state]) if budget_state in BUDGET_TEXT else ""
                    delta = core.price_delta(row["previous"], item.price, cc)
                    if delta:
                        magnitude = percent_change(row["previous"], item.price)
                        value = f"{value}  {delta} · {magnitude}"
                    cell.setToolTip(" · ".join(filter(None, (value, conversion, budget))))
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
                if col == 3:
                    cell.setData(Qt.UserRole + 6, row["stamp"])
                    cell.setToolTip(
                        datetime.fromtimestamp(row["stamp"]).strftime("%d.%m.%Y %H:%M:%S")
                    )
                if col == 4:
                    cell.setData(Qt.UserRole + 5, bool(row["repeat"]))
                    cell.setToolTip(" · ".join(tags))
                self.setItem(i, col, cell)
        if rows:
            self.setCurrentCell(index, 0)
        if rows and keep == self.currentItem().data(Qt.UserRole):
            self.verticalScrollBar().setValue(scroll)
        self.horizontalHeaderItem(1).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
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
            if QDesktopServices.openUrl(QUrl(url)):
                self.opened.emit()

    def copy_url(self):
        if url := self.url():
            QApplication.clipboard().setText(url)
            self.copied.emit()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            self.copy_url()
        else:
            super().keyPressEvent(event)
