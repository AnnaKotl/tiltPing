"""Local Telegram sign-in and per-search source selection."""

import re
from io import BytesIO

import segno
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from desktop.i18n import t
from desktop.telegram_reader import Catalog, Failure, Reader
from desktop.ui import button, icon, label, line


def qr_image(url):
    png = BytesIO()
    segno.make_qr(url, error="m").save(png, kind="png", scale=6, border=4)
    image = QPixmap()
    image.loadFromData(png.getvalue(), "PNG")
    return image


def end_session(reader, parent):
    if not reader.close():
        QMessageBox.warning(
            parent,
            "Telegram",
            t(
                "Вихід з Telegram не підтверджено. Відкрий Налаштування → Пристрої в Telegram і заверши сеанс tiltPing Desktop."
            ),
        )


class Login(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Читання Telegram"))
        self.setFixedWidth(510)
        self.reader = None
        self.catalog = None
        self.pending = None
        self.phase = "start"
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 20)
        box.setSpacing(12)
        box.addWidget(label(t("Вхід у Telegram"), "heading"))
        self.hint = label(
            t(
                "1. Увійди на my.telegram.org і відкрий API development tools. Створи застосунок, якщо списку ключів ще немає."
            )
        )
        box.addWidget(self.hint)
        box.addLayout(
            line(
                button(
                    "my.telegram.org ↗",
                    lambda: QDesktopServices.openUrl(QUrl("https://my.telegram.org")),
                    "flat",
                ),
                button(
                    t("Інструкція Telegram ↗"),
                    lambda: QDesktopServices.openUrl(
                        QUrl("https://core.telegram.org/api/obtaining_api_id")
                    ),
                    "flat",
                ),
                None,
            )
        )
        box.addWidget(label(t("2. Скопіюй API ID та API Hash сюди. Зберігай їх у себе."), "muted"))
        self.app_id = QLineEdit()
        self.key = QLineEdit()
        self.password = QLineEdit()
        for field, title in (
            (self.app_id, "API ID"),
            (self.key, "API Hash"),
            (self.password, t("Пароль двоетапної перевірки")),
        ):
            field.setAccessibleName(title)
            field.setPlaceholderText(title)
            if field is not self.app_id:
                field.setEchoMode(QLineEdit.Password)
            box.addWidget(field)
        self.password.hide()
        box.addWidget(
            label(
                t(
                    "3. Отримай QR. На телефоні відкрий Telegram → Налаштування → Пристрої → Підключити пристрій."
                ),
                "muted",
            )
        )
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.hide()
        box.addWidget(self.qr)
        box.addWidget(
            label(
                t(
                    "Це повний вхід в акаунт. Telegram повертає список діалогів з останніми повідомленнями, зокрема особистими. Історію читаємо лише у вибраних групах і каналах. Сеанс і збіги залишаються в пам’яті до виходу. Для OLX, Prom і бота цей вхід не потрібен."
                ),
                "muted",
            )
        )
        self.error = label("", "warning")
        box.addWidget(self.error)
        self.go = button(t("Отримати QR"), self.submit, "primary")
        box.addLayout(line(None, button(t("Скасувати"), self.reject), self.go))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.password.returnPressed.connect(self.submit)
        if app := QApplication.instance():
            app.aboutToQuit.connect(self.cancel_pending)

    def cancel_pending(self):
        if self.reader and not self.catalog:
            self.reject()

    def run(self, action, *args):
        self.go.setEnabled(False)
        self.error.clear()
        self.pending = self.reader.submit(action, *args)
        self.timer.start(150)

    def submit(self):
        if self.timer.isActive():
            return
        if self.phase == "password":
            if self.password.text():
                self.run(self.reader.unlock, self.password.text())
                self.password.setText("")
            return
        if self.phase == "authorized":
            self.run(self.reader.list_sources)
            return
        api_id = self.app_id.text().strip()
        api_hash = self.key.text().strip()
        if not re.fullmatch("[1-9][0-9]{0,9}", api_id) or not re.fullmatch(
            "[0-9a-fA-F]{32}", api_hash
        ):
            self.error.setText(t("Перевір API ID та 32 символи API Hash."))
            return
        if self.reader:
            end_session(self.reader, self)
        self.reader = Reader()
        self.app_id.hide()
        self.key.hide()
        self.hint.setText(t("Підключаюся до Telegram…"))
        self.run(self.reader.start, api_id, api_hash)

    def poll(self):
        if not self.pending.done():
            return
        self.timer.stop()
        result = self.pending.result()
        self.pending = None
        self.qr.clear()
        self.qr.hide()
        if isinstance(result, Failure):
            self.error.setText(result.message)
            self.go.setEnabled(True)
            if self.phase == "start":
                self.app_id.show()
                self.key.show()
                self.hint.setText(t("Спробуй знову отримати QR."))
            return
        if isinstance(result, Catalog):
            self.catalog = result
            self.accept()
        elif result == "password":
            self.phase = result
            self.password.show()
            self.password.setFocus()
            self.hint.setText(t("Telegram запитує пароль двоетапної перевірки."))
            self.go.setText(t("Увійти"))
            self.go.setEnabled(True)
        elif result == "authorized":
            self.phase = result
            self.password.hide()
            self.app_id.setText("")
            self.key.setText("")
            self.hint.setText(t("Завантажую папки, канали й групи…"))
            self.go.setText(t("Завантажити"))
            self.run(self.reader.list_sources)
        else:
            self.run(self.reader.confirm)
            self.hint.setText(
                t(
                    "На телефоні відкрий Telegram → Налаштування → Пристрої → Під’єднати пристрій. Відскануй код. Нікому його не показуй."
                )
            )
            self.qr.setPixmap(qr_image(result))
            self.qr.show()

    def done(self, result):
        self.timer.stop()
        self.pending = None
        for field in (self.key, self.app_id, self.password, self.qr):
            if isinstance(field, QLineEdit):
                field.setText("")
            else:
                field.clear()
        if not result and self.reader:
            end_session(self.reader, self)
            self.reader = None
        super().done(result)


class FolderBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        icon("down", self.palette().text().color().name()).paint(
            painter, self.width() - 24, self.height() // 2 - 8, 16, 16
        )
        painter.end()


class Picker(QDialog):
    def __init__(self, parent, catalog, selection, send):
        super().__init__(parent)
        self.setWindowTitle(t("Чати для пошуку"))
        self.resize(570, 620)
        self.setMinimumWidth(480)
        self.catalog = catalog
        self.selection = set(selection)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(10)
        box.addWidget(label(t("Де шукати в Telegram"), "heading"))
        box.addWidget(
            label(
                t(
                    "Вибери всю папку або окремі чати. Нові чати з папки автоматично не додаватимуться."
                ),
                "muted",
            )
        )
        self.folder = FolderBox()
        self.folder.setMaximumWidth(245)
        self.folder.setAccessibleName(t("Папка Telegram"))
        self.folder.addItem(t("Усі канали й групи"), None)
        self.folder.addItem(t("Вибрані чати"), "selected")
        for fid, name in catalog.folders.items():
            self.folder.addItem(name, fid)
        self.find = QLineEdit()
        self.find.setPlaceholderText(t("Назва каналу або групи"))
        self.find.setAccessibleName(t("Назва чату"))
        self.find.setClearButtonEnabled(True)
        box.addLayout(line(self.folder, self.find))
        self.chats = QListWidget()
        self.chats.setAccessibleName(t("Канали та групи"))
        self.chats.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items = {}
        for token, source in sorted(
            catalog.sources.items(), key=lambda pair: pair[1].title.casefold()
        ):
            item = QListWidgetItem(f"{source.title}   ·   {t(source.kind)}")
            item.setData(Qt.UserRole, token)
            item.setCheckState(Qt.Checked if token in self.selection else Qt.Unchecked)
            self.chats.addItem(item)
            self.items[token] = item
        self.count = label("", "muted")
        self.all = button(t("Усі видимі"), lambda: self.check(True))
        self.none = button(t("Зняти вибір"), lambda: self.check(False))
        box.addLayout(line(self.count, None, self.all, self.none))
        box.addWidget(self.chats, 1)
        self.send = QCheckBox(t("Сповіщати про збіги через мого бота"))
        self.send.setChecked(send)
        box.addWidget(self.send)
        box.addWidget(
            label(
                t(
                    "Бот отримає ціну та посилання, якщо його прив’язано до цього ж акаунта. Текст допису залишиться на ПК."
                ),
                "muted",
            )
        )
        missing = self.selection.difference(catalog.sources)
        if missing:
            box.addWidget(
                label(
                    t(
                        "Недоступні чати ({n}) буде вилучено з вибору після збереження.",
                        n=len(missing),
                    ),
                    "warning",
                )
            )
        box.addLayout(
            line(
                None,
                button(t("Скасувати"), self.reject),
                button(t("Застосувати"), self.accept, "primary"),
            )
        )
        self.none.setToolTip(t("Зняти позначки лише з видимих чатів"))
        if not catalog.sources:
            box.insertWidget(
                3,
                label(
                    t("Немає доступних груп чи каналів. Перевір акаунт або обмеження Telegram."),
                    "warning",
                ),
            )
        self.folder.currentIndexChanged.connect(self.refresh)
        self.find.textChanged.connect(self.refresh)
        self.chats.itemChanged.connect(self.refresh)
        self.refresh()

    def check(self, checked):
        self.chats.blockSignals(True)
        for item in self.items.values():
            if not item.isHidden():
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.chats.blockSignals(False)
        self.refresh()

    def refresh(self):
        fid = self.folder.currentData()
        term = self.find.text().strip().casefold()
        self.selection = set()
        visible = 0
        for token, item in self.items.items():
            source = self.catalog.sources[token]
            checked = item.checkState() == Qt.Checked
            if checked:
                self.selection.add(token)
            here = fid is None or fid in source.folders or (fid == "selected" and checked)
            show = here and term in source.title.casefold()
            visible += int(show)
            item.setHidden(not show)
        self.count.setText(
            t("Вибрано {n} · видно {visible}", n=len(self.selection), visible=visible)
        )
        self.all.setText(
            t("Вибрати папку") if isinstance(fid, int) and not term else t("Усі видимі")
        )
        self.all.setEnabled(bool(visible))
        self.none.setEnabled(bool(visible))
