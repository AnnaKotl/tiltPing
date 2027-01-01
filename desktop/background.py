"""Optional tray controls. Never hide the only window without a way back."""

import json
from time import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from desktop import currency, core
from desktop.i18n import t
from desktop.ui import accent, button, icon, label, line


class Spinner(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(20, 20)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        self.timer.start(75)

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(accent(self.window().dark)), 2, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(3, 3, 14, 14, -int(time() * 400) % 360 * 16, 260 * 16)


class Tray(QSystemTrayIcon):
    def __init__(self, window):
        super().__init__(icon("pulse", "#12b9c6"), window)
        self.window = window
        self.destination = None
        self.exiting = False
        self.setToolTip("tiltPing · BETA")
        self.menu = QMenu(window)
        self.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.populate)
        self.activated.connect(self.activate)
        self.messageClicked.connect(self.follow)
        self.populate()
        self.show()

    def populate(self):
        self.menu.clear()
        self.menu.addAction(t("Відкрити tiltPing"), self.reveal)
        self.menu.addAction(t("Перевірити активні пошуки"), self.check_all)
        self.menu.addAction(t("Призупинити всі пошуки"), self.pause_all)
        self.menu.addSeparator()
        self.menu.addAction(t("Завершити роботу"), self.quit)

    def activate(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.reveal()

    def reveal(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def quit(self):
        if QApplication.activeModalWidget():
            QApplication.activeModalWidget().raise_()
            return
        self.exiting = True
        QApplication.quit()

    def check_all(self):
        w = self.window
        if not w.timer.isActive() or QApplication.activeModalWidget():
            return
        for row in w.db.execute("SELECT id,rev,cfg FROM watches WHERE active=1"):
            token = (row["id"], row["rev"])
            cfg = json.loads(row["cfg"])
            if cfg["sources"] and not w.runner.busy(token):
                w.runner.manual.add(token)
            if w.chats and cfg.get("chats") and not w.chats.busy(token):
                w.chats.manual.add(token)
        w.chat_info()

    def pause_all(self):
        from desktop.window import confirm

        w = self.window
        if QApplication.activeModalWidget():
            return
        self.reveal()
        if w.ident and confirm(
            w, t("Призупинити всі пошуки?"), t("Кожен пошук можна відновити окремо.")
        ):
            with w.db:
                w.db.execute("UPDATE watches SET active=0,rev=rev+1,due=0 WHERE active=1")
            w.runner.clear()
            if w.chats:
                w.chats.clear()
            w.delivery.queue.clear()
            w.reload()

    def notify(self, ident, alerts, chat=False):
        w = self.window
        if not self.supportsMessages() or not w.settings.value("notifications", True, type=bool):
            return
        # Qt reports a click without a message ID. Never open a remote link from it.
        key = None
        title = "tiltPing"
        body = t("Оновлень у пошуку · {n}", n=len(alerts))
        if not chat and len(alerts) == 1:
            item, previous = alerts[0]
            key = item.key
            if w.settings.value("previews", False, type=bool):
                title = "tiltPing · " + item.title[:64]
                cc = currency.code(item)
                body = (
                    core.price(previous, cc) + " → " if previous else t("Нове · ")
                ) + core.price(item.price, cc)
        self.destination = ident, key
        self.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 7000)

    def follow(self):
        self.reveal()
        if not self.destination or QApplication.activeModalWidget():
            return
        ident, key = self.destination
        w = self.window
        for i in range(w.watches.count()):
            if w.watches.item(i).data(Qt.UserRole) == ident:
                w.watches.setCurrentRow(i)
                w.reset_filters()
                w.tabs.setCurrentIndex(1)
                if key:
                    w.table.select_key(key)
                    if w.table.key() == key:
                        w.show_listing()
                return

    def close_choice(self):
        w = self.window
        mode = w.settings.value("onClose", "ask")
        if mode in ("hide", "quit"):
            return mode
        d = QDialog(w)
        d.setWindowTitle("tiltPing")
        layout = QVBoxLayout(d)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        layout.addWidget(label(t("Продовжувати пошук у фоні?"), "heading"))
        layout.addWidget(
            label(
                t(
                    "Згорнуте вікно можна відкрити через значок tiltPing. Під час сну комп’ютера або після виходу перевірки зупиняться."
                ),
                "muted",
            )
        )
        remember = QCheckBox(t("Запам’ятати мій вибір"))
        layout.addWidget(remember)
        layout.addLayout(
            line(
                button(t("Назад"), d.reject, "flat"),
                None,
                button(t("Завершити роботу"), lambda: d.done(2)),
                button(t("Згорнути"), d.accept, "primary"),
            )
        )
        d.setFixedWidth(490)
        result = d.exec()
        mode = {1: "hide", 2: "quit"}.get(result, "cancel")
        if result and remember.isChecked():
            w.settings.setValue("onClose", mode)
        d.deleteLater()
        return mode
