import json
import sqlite3
from time import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from desktop import core, telegram_scan
from desktop.chat_dialogs import Login, end_session
from desktop.dialogs import PairDialog, SearchDialog, SearchForm
from desktop.results import Results, stamp
from desktop.runner import Delivery, Runner
from desktop.ui import Action, button, label, line, stylesheet


class Window(QWidget):
    def __init__(self, db, settings=None):
        super().__init__()
        self.db = db
        self.runner = Runner(db)
        self.delivery = Delivery()
        self.ident = None
        self.limit = 100
        self.setWindowTitle("tiltPing Desktop")
        self.setObjectName("main")
        self.settings = settings
        system_dark = QApplication.styleHints().colorScheme() == Qt.Dark
        self.dark = settings.value("dark", system_dark, type=bool) if settings else system_dark
        self.setMinimumSize(875, 530)
        self.resize(1100, 680)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.sidebar = sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(255)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(14)
        self.theme = Action("moon", "Темна тема", self.change_theme)
        self.add = Action("plus", "Новий пошук", self.create)
        side.addLayout(line(label("tiltPing", "brand"), None, self.add))
        self.watches_label = label("Пошуки", "muted")
        side.addWidget(self.watches_label)
        self.watches = QListWidget()
        self.watches.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.watches.setAccessibleName("Пошуки")
        self.watches.currentItemChanged.connect(self.select)
        side.addWidget(self.watches, 1)
        self.chats = None
        self.login = button("Увійти в Telegram", self.account)
        side.addWidget(label("Пошук у чатах", "muted"))
        side.addWidget(self.login)
        self.tg_status = label("Сповіщення на телефон", "muted")
        side.addWidget(self.tg_status)
        self.test = button("Надіслати тест", self.test_delivery)
        self.test.hide()
        side.addWidget(self.test)
        self.tg = button("Підключити бота", self.telegram)
        side.addWidget(self.tg)
        side.addLayout(line(self.theme, None, Action("info", "Як працює пошук", self.help)))
        root.addWidget(sidebar)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        empty = QWidget()
        intro = QVBoxLayout(empty)
        intro.setAlignment(Qt.AlignCenter)
        self.first = SearchForm(connect_reader=self.connect_reader)
        self.first.setFixedWidth(510)
        self.first.saved.connect(self.save_first)
        intro.addWidget(self.first)
        self.first.terms.setFocus()
        self.stack.addWidget(empty)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 21, 22, 16)
        layout.setSpacing(11)
        self.heading = label("", "heading")
        self.pause = Action("pause", "Призупинити", self.toggle)
        layout.addLayout(
            line(
                self.heading,
                None,
                self.pause,
                Action("edit", "Редагувати пошук", self.edit),
                Action("trash", "Видалити пошук", self.remove),
            )
        )
        self.subtitle = label("", "muted")
        self.status = label("", "warning")
        layout.addWidget(self.subtitle)
        layout.addWidget(self.status)
        self.chat_status = label("", "muted")
        layout.addWidget(self.chat_status)
        self.tabs = QTabBar()
        self.tabs.addTab("Знайдено")
        self.tabs.addTab("Зміни")
        self.tabs.currentChanged.connect(self.reset_list)
        layout.addLayout(line(self.tabs, None))
        self.table = Results()
        self.table.itemSelectionChanged.connect(self.details)
        layout.addWidget(self.table, 1)
        self.detail = label("", "muted")
        self.detail.setMaximumHeight(86)
        layout.addWidget(self.detail)
        self.more = button("Показати ще", self.extend)
        self.copy = Action("copy", "Скопіювати посилання", self.table.copy_url)
        self.open_button = button("Відкрити оголошення ↗", self.table.open_link, "primary")
        layout.addLayout(line(self.more, None, self.copy, self.open_button))
        self.stack.addWidget(page)
        self.apply_theme()
        self.reload()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(700)

    def apply_theme(self):
        self.setStyleSheet(stylesheet(self.dark))
        name, title = ("sun", "Світла тема") if self.dark else ("moon", "Темна тема")
        self.theme.update_action(name, title)
        for action in self.findChildren(Action):
            action.ensurePolished()
            action.update_action(action.name, action.accessibleName())

    def change_theme(self):
        self.dark = not self.dark
        self.apply_theme()
        if self.settings:
            self.settings.setValue("dark", self.dark)
        self.render()

    def help(self):
        QMessageBox.information(
            self,
            "Пошук на цьому комп’ютері",
            "Згорни вікно, щоб пошук тривав. Під час сну або після виходу перевірки зупиняються.\n\n"
            "Кожен сайт перевіряємо з першої сторінки. Після першого збору у «Змінах» з’являються нові збіги "
            "й зниження цін. Виділена ціна вкладається в бюджет.\n\n"
            "OLX і Prom працюють без Telegram. Для пошуку в чатах увійди у свій акаунт. Під час перевірки читаємо до 100 останніх дописів у кожному вибраному чаті. Перший збір тихий. При виході з акаунта збіги Telegram зникають.\n\n"
            "Бот для сповіщень підключається окремо. Для збігів із чатів дозволь сповіщення у виборі чатів.",
        )

    def save_first(self, cfg):
        if self.ident is None:
            self.ident = core.save(self.db, cfg)
            self.reload()
            self.tabs.setCurrentIndex(0)

    def connect_reader(self, parent):
        if self.chats is None:
            if not telegram_scan.memory_only(self.db):
                QMessageBox.warning(
                    parent,
                    "Telegram",
                    "Ця збірка SQLite не гарантує зберігання в пам’яті. Пошук у чатах вимкнено. Пошук на сайтах працює.",
                )
                return None
            dialog = Login(parent)
            success = dialog.exec()
            if success:
                self.chats = telegram_scan.ChatScan(self.db, dialog.reader, dialog.catalog)
                self.login.setText("Вийти з акаунта")
            dialog.deleteLater()
        return self.chats.catalog if self.chats else None

    def account(self):
        if self.chats is None:
            self.connect_reader(self)
        elif (
            QMessageBox.question(
                self,
                "Вийти з Telegram?",
                "Збіги з чатів зникнуть з пам’яті. Умови пошуку залишаться на ПК.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.disconnect_reader()

    def disconnect_reader(self):
        if self.chats is None:
            return
        reader = self.chats.reader
        self.chats = None
        self.delivery.clear_chats()
        self.login.setText("Увійти в Telegram")
        self.table.clearContents()
        self.detail.clear()
        try:
            with self.db:
                telegram_scan.forget(self.db)
            if self.ident:
                self.select(self.watches.currentItem())
        finally:
            end_session(reader, self)

    def shutdown(self):
        self.timer.stop()
        self.delivery = Delivery()
        self.disconnect_reader()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)

    def chat_info(self):
        if not self.ident or not self.cfg.get("chats") or self.chat_token is None:
            self.chat_status.hide()
            return
        if self.chats is None:
            text = "Увійди в Telegram для перевірки чатів."
        else:
            text = self.chats.status(self.chat_token)
            if self.cfg.get("chat_alerts") and not self.same_account():
                text += " · Для сповіщень підключи бота тим самим акаунтом."
        self.chat_status.setText("Telegram · " + text)
        self.chat_status.show()

    def same_account(self):
        return (
            self.chats and self.delivery.account and self.delivery.account[1] == self.chats.catalog.owner
        )

    def test_delivery(self):
        self.delivery.queue.append("tiltPing · сповіщення працюють. Можна згортати вікно на ПК.")
        self.tg_status.setText("Тест у черзі. Перевір чат у Telegram.")

    def telegram(self):
        if self.delivery.account:
            self.delivery = Delivery()
            self.test.hide()
            self.tg.setText("Підключити бота")
            self.tg_status.setText("Сповіщення на телефон")
            return
        dialog = PairDialog(self)
        if dialog.exec():
            self.delivery.account = dialog.account
            self.test.show()
            self.tg.setText("Від’єднати бота")
            self.tg_status.setText("Бот підключений до виходу")
        dialog.token.clear()
        dialog.deleteLater()

    def create(self):
        self.configure(None)

    def edit(self):
        self.configure(self.ident)

    def configure(self, ident):
        dialog = SearchDialog(self, self.cfg if ident else None)
        if dialog.exec():
            if ident:
                self.delivery.clear_chats(ident)
            self.ident = core.save(self.db, dialog.cfg, ident)
            self.limit = 100
            self.reload()
            self.tabs.setCurrentIndex(0)
        dialog.deleteLater()

    def toggle(self):
        self.delivery.clear_chats(self.ident)
        core.toggle(self.db, self.ident)
        self.reload()

    def remove(self):
        if (
            QMessageBox.question(
                self,
                "Видалити пошук?",
                "Пошук і його локальну історію буде видалено.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.delivery.clear_chats(self.ident)
            with self.db:
                self.db.execute("DELETE FROM watches WHERE id=?", (self.ident,))
            self.reload()

    def reload(self):
        self.watches.blockSignals(True)
        self.watches.clear()
        current = 0
        for i, row in enumerate(self.db.execute("SELECT * FROM watches ORDER BY id")):
            cfg = json.loads(row["cfg"])
            state = f"{cfg['minutes']} хв" if row["active"] else "Пауза"
            sources = " + ".join(core.SOURCES[s] for s in cfg["sources"])
            if cfg.get("chats"):
                sources = (sources + " + " if sources else "") + "TG"
            item = QListWidgetItem(f"{cfg['name']}\n{sources}  ·  {state}")
            item.setData(Qt.UserRole, row["id"])
            self.watches.addItem(item)
            if row["id"] == self.ident:
                current = i
        self.watches.setCurrentRow(current)
        self.watches.blockSignals(False)
        self.watches_label.setText(
            f"Пошуки   {self.watches.count()}"
            if self.watches.count()
            else "Тут з’являться збережені пошуки."
        )
        self.add.setVisible(bool(self.watches.count()))
        self.select(self.watches.currentItem())

    def select(self, item):
        self.stack.setCurrentIndex(1 if item else 0)
        ident = item.data(Qt.UserRole) if item else None
        if ident != self.ident:
            self.limit = 100
        self.ident = ident
        if not ident:
            self.table.setRowCount(0)
            self.detail.clear()
            for field in self.first.errors:
                field.clear()
                self.first.errors[field].clear()
            self.first.message.clear()
            self.first.reset_chats()
            self.first.sources["olx"].setChecked(True)
            self.first.sources["prom"].setChecked(False)
            self.first.interval.setValue(15)
            self.first.terms.setFocus()
            return
        row = self.db.execute("SELECT * FROM watches WHERE id=?", (ident,)).fetchone()
        self.cfg = cfg = json.loads(row["cfg"])
        self.chat_token = (ident, row["rev"]) if row["active"] else None
        self.chat_info()
        self.heading.setText(cfg["name"])
        if row["active"]:
            self.pause.update_action("pause", "Призупинити пошук")
        else:
            self.pause.update_action("play", "Продовжити пошук")
        info = "   ·   ".join(
            filter(
                None,
                (
                    "До " + core.price(cfg["budget_uah"]) if cfg["budget_uah"] else "",
                    "Перевірено " + stamp(row["checked"]) if row["checked"] else "",
                    (
                        "Наступна перевірка " + stamp(row["due"])
                        if row["due"] > time()
                        else "Очікує перевірки"
                    )
                    if row["active"]
                    else "На паузі",
                ),
            )
        )
        if not cfg["sources"]:
            info = " · ".join(
                filter(
                    None,
                    (
                        "До " + core.price(cfg["budget_uah"]) if cfg["budget_uah"] else "",
                        "" if row["active"] else "На паузі",
                    ),
                )
            )
        self.subtitle.setText(info)
        self.subtitle.setVisible(bool(info))
        self.status.setText(row["status"])
        self.status.setVisible(bool(self.status.text()))
        self.render()

    def extend(self):
        self.limit += 100
        self.render()

    def reset_list(self):
        self.limit = 100
        self.render()

    def render(self):
        if not self.ident:
            return
        changes = self.tabs.currentIndex()
        query = (
            "SELECT * FROM all_events WHERE watch=? ORDER BY stamp DESC,id DESC LIMIT ?"
            if changes
            else "SELECT *,NULL AS previous,seen AS stamp FROM all_listings WHERE watch=? ORDER BY seen DESC,key DESC LIMIT ?"
        )
        rows = self.db.execute(query, (self.ident, self.limit + 1)).fetchall()
        self.more.setVisible(len(rows) > self.limit)
        for tab, name, table in ((0, "Знайдено", "listings"), (1, "Зміни", "events")):
            count = self.db.execute(
                f"SELECT count(*) FROM all_{table} WHERE watch=?", (self.ident,)
            ).fetchone()[0]
            self.tabs.setTabText(tab, f"{name}   {count}")
        self.table.display(rows[: self.limit], self.cfg, changes, self.dark)
        self.details()

    def details(self):
        selected = self.table.currentItem()
        self.copy.setEnabled(bool(self.table.url()))
        self.open_button.setEnabled(bool(self.table.url()))
        self.detail.setText(
            selected.data(Qt.UserRole + 1)
            if selected
            else ("Змін поки немає." if self.tabs.currentIndex() else "Збережених збігів поки немає.")
        )
        self.detail.setVisible(bool(self.detail.text()))

    def tick(self):
        try:
            reports = self.runner.tick(int(time()))
            if reports:
                for ident, alerts in reports.items():
                    if alerts:
                        row = self.db.execute("SELECT cfg FROM watches WHERE id=?", (ident,)).fetchone()
                        cfg = json.loads(row[0])
                        QApplication.alert(self, 5000)
                        self.setWindowTitle(f"Оновлено · {cfg['name']} (+{len(alerts)}) — tiltPing")
                        if self.delivery.account:
                            self.delivery.queue.extend(core.summaries(cfg, alerts))
                if self.ident in reports:
                    self.select(self.watches.currentItem())
            if self.chats:
                updates = self.chats.tick(int(time()))
                for ident, (alerts, notify) in updates.items():
                    if alerts:
                        QApplication.alert(self, 5000)
                        if notify and self.same_account():
                            self.delivery.enqueue_chats(ident, telegram_scan.phone_messages(alerts))
                if self.ident in updates:
                    self.render()
            self.chat_info()
            sent = self.delivery.tick()
            if sent is False:
                self.tg_status.setText("Не вдалося надіслати в Telegram. Перевір «Зміни» на ПК.")
            elif sent is True:
                self.tg_status.setText("Надіслано в Telegram · " + stamp(time()))
        except sqlite3.Error:
            self.timer.stop()
            QMessageBox.critical(
                self, "Локальна база", "Перевір вільне місце й доступ до папки. Перевірки зупинено."
            )
