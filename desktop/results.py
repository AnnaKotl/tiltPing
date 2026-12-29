import html
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
)

import monitor
from desktop import core
from sites import Item


def stamp(ts):
    when = datetime.fromtimestamp(ts)
    return when.strftime("%H:%M" if when.date() == datetime.now().date() else "%d.%m %H:%M")


class Results(QTableWidget):
    def __init__(self):
        super().__init__(0, 4)
        self.setAccessibleName("Оголошення")
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(49)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.setColumnWidth(2, 94)
        self.setColumnWidth(3, 115)
        self.cellActivated.connect(self.open_link)

    def display(self, rows, cfg, changes, dark):
        selected = self.currentItem()
        keep = selected.data(Qt.UserRole) if selected else None
        self.blockSignals(True)
        self.clearContents()
        self.setRowCount(len(rows))
        self.setHorizontalHeaderLabels(
            ["Оголошення", "Ціна", "Джерело", "Зміна" if changes else "Останній збіг"]
        )
        index = 0
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        mono.setPixelSize(13)
        for i, row in enumerate(rows):
            item = Item(row["key"], row["title"], row["price"], row["url"])
            site = item.key.split("/")[0]
            prefix = (
                (core.price(row["previous"]) + " → " if row["previous"] else "Нове · ")
                if changes
                else ""
            )
            notes = item.title if site == "tg" else " · ".join(monitor.match_notes(cfg, item))
            budget = cfg["budget_uah"]
            good = (
                budget
                and item.price
                and item.price <= budget
                and not monitor.group_price(cfg, item.title)
            )
            data = (site, item.url, row["stamp"])
            if keep == data:
                index = i
            values = (
                item.title,
                prefix + core.price(item.price),
                core.SOURCES[site],
                stamp(row["stamp"]),
            )
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.UserRole, data)
                cell.setData(Qt.UserRole + 1, notes)
                cell.setToolTip("<p>" + html.escape(item.title[:300]) + "</p>")
                if col == 1:
                    font = cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                    if good:
                        cell.setForeground(QColor("#ffb188" if dark else "#a74321"))
                if col == 3:
                    cell.setFont(mono)
                self.setItem(i, col, cell)
        self.resizeColumnToContents(1)
        self.setColumnWidth(1, max(116, self.columnWidth(1) + 20))
        if rows:
            self.setCurrentCell(index, 0)
        self.blockSignals(False)

    def url(self):
        cell = self.currentItem()
        if cell:
            site, url, _ = cell.data(Qt.UserRole)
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
