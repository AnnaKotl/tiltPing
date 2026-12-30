import io
import json
import sqlite3
from html import escape
from time import time

from PySide6.QtCore import QIODevice, QSaveFile, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QStackedWidget,
    QTabBar,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from desktop import core, history, i18n, marks, preferences, telegram_scan
from desktop.chat_dialogs import FolderBox, Login, end_session
from desktop.dialogs import PairDialog, SearchDialog, SearchForm
from desktop.i18n import t
from desktop.results import Results, TwoLines, stamp
from desktop.runner import Delivery, Runner
from desktop.ui import Action, accent, button, icon, label, line, stylesheet


def confirm(parent, title, text):
    box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.Yes | QMessageBox.No, parent)
    box.button(QMessageBox.Yes).setText(t("Так"))
    box.button(QMessageBox.No).setText(t("Ні"))
    box.setDefaultButton(QMessageBox.No)
    result = box.exec()
    box.deleteLater()
    return result == QMessageBox.Yes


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
        self.chats = None
        i18n.set_language(settings.value("language", "uk") if settings else "uk")
        QHBoxLayout(self).setContentsMargins(0, 0, 0, 0)
        self.build()
        QShortcut(QKeySequence.New, self, activated=self.create)
        QShortcut(QKeySequence("F1"), self, activated=self.help)
        QShortcut(QKeySequence.Preferences, self, activated=self.preferences)
        QShortcut(QKeySequence.Refresh, self, activated=self.check_now)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(700)

    def build(self):
        self.shell = QWidget()
        self.layout().addWidget(self.shell)
        root = QHBoxLayout(self.shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(245)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(11)
        self.theme = Action("moon", t("Темна тема"), self.change_theme)
        self.add = Action("plus", t("Новий пошук"), self.create)
        self.logo = label("")
        self.logo.setFixedSize(30, 30)
        side.addLayout(line(self.logo, label("tiltPing", "brand"), None, self.add))
        side.addSpacing(12)
        self.watches_label = label(t("Пошуки"), "muted")
        side.addWidget(self.watches_label)
        self.watches = QListWidget()
        self.watches.setItemDelegate(TwoLines(self.watches))
        self.watches.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.watches.setAccessibleName(t("Пошуки"))
        self.watches.currentItemChanged.connect(self.select)
        side.addWidget(self.watches, 1)
        self.login = button(t("Увійти в Telegram"), self.account)
        side.addWidget(label(t("Пошук у чатах"), "muted"))
        side.addWidget(self.login)
        self.tg_status = label(t("Сповіщення на телефон"), "muted")
        side.addWidget(self.tg_status)
        self.test = button(t("Надіслати тест"), self.test_delivery)
        self.test.hide()
        side.addWidget(self.test)
        self.tg = button(t("Підключити бота"), self.telegram)
        side.addWidget(self.tg)
        if self.chats:
            self.login.setText(t("Вийти з акаунта"))
        if self.delivery.account:
            self.test.show()
            self.tg.setText(t("Від’єднати бота"))
            self.tg_status.setText(t("Бот підключений до виходу"))
        self.share_button = Action(
            "share", t("Поділитися tiltPing · скопіювати посилання на GitHub"), self.share
        )
        self.settings_button = Action("settings", t("Налаштування"), self.preferences)
        side.addWidget(QFrame(objectName="rule"))
        side.addLayout(
            line(
                self.settings_button,
                self.theme,
                None,
                self.share_button,
                Action("info", t("Довідка"), self.help),
            )
        )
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
        self.pause = Action("pause", t("Призупинити"), self.toggle)
        self.refresh = Action("refresh", t("Перевірити зараз"), self.check_now)
        self.progress = label("", "muted")
        layout.addLayout(
            line(
                self.heading,
                None,
                self.progress,
                self.refresh,
                self.pause,
                Action("edit", t("Редагувати пошук"), self.edit),
                Action("trash", t("Видалити пошук"), self.remove),
            )
        )
        self.subtitle = label("", "muted")
        self.status = label("", "warning")
        layout.addWidget(self.subtitle)
        layout.addWidget(self.status)
        self.chat_status = label("", "muted")
        layout.addWidget(self.chat_status)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.counts = [0, 0]
        self.tabs.addTab(t("Знайдено"))
        self.tabs.addTab(t("Зміни"))
        self.tabs.currentChanged.connect(self.reset_list)
        self.filter = FolderBox()
        self.filter.setAccessibleName(t("Фільтр оголошень"))
        self.filter.setToolTip(t("Показати оголошення за позначкою або напрямком зміни ціни"))
        self.filter.addItems(
            [
                t("Актуальні"),
                t("Усі"),
                t("Відстежую"),
                t("Обране"),
                t("Є контакт"),
                t("Не цікаво"),
                t("Закриті"),
                t("Без сповіщень"),
                t("Можливі повтори"),
                t("Зниження"),
                t("Зростання"),
            ]
        )
        self.filter.currentIndexChanged.connect(self.reset_list)
        self.analyze = Action("chart", t("Аналіз усіх збережених цін цього пошуку"), self.analyse)
        self.analyze.setCheckable(True)
        self.download = Action(
            "export", t("Експорт CSV · лише OLX і Prom за поточним фільтром"), self.export
        )
        layout.addLayout(line(self.tabs, None, self.filter, self.analyze, self.download))
        self.summary = label("", "summary")
        self.summary.setToolTip(
            t("Усі ціни пошуку без групових і невідомих. Враховує також повтори й закриті позиції.")
        )
        self.summary.hide()
        layout.addWidget(self.summary)
        self.table = Results()
        self.table.itemSelectionChanged.connect(self.details)
        layout.addWidget(self.table, 1)
        self.detail = label("", "muted")
        self.detail.setMaximumHeight(54)
        layout.addWidget(self.detail)
        self.more = button(t("Показати ще"), self.extend)
        self.copy = Action("copy", t("Скопіювати посилання"), self.table.copy_url)
        self.open_button = button(t("Відкрити оголошення ↗"), self.table.open_link, "primary")
        self.flags = {}
        for flag, title in zip(
            marks.FLAGS,
            [
                t("Відстежувати · закріпити вгорі"),
                t("В обране"),
                t("Почали спілкування"),
                t("Не цікаво · вимкнути сповіщення"),
                t("Продано або неактуально · вимкнути сповіщення"),
                t("Вимкнути сповіщення про цю назву та її повтори в цьому джерелі"),
            ],
        ):
            action = Action(flag, title, lambda _, key=flag: self.mark(key))
            action.setCheckable(True)
            action.title = title
            self.flags[flag] = action
        self.more.setObjectName("flat")
        self.more.setToolTip(self.more.text())
        self.more.setText(t("Ще"))
        layout.addLayout(line(*self.flags.values(), None, self.more, self.copy, self.open_button))
        self.stack.addWidget(page)
        self.apply_theme()
        self.reload()

    def apply_theme(self):
        self.logo.setPixmap(icon("pulse", accent(self.dark)).pixmap(30, 30))
        self.setStyleSheet(stylesheet(self.dark))
        name, title = ("sun", t("Світла тема")) if self.dark else ("moon", t("Темна тема"))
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
        guide = preferences.Guide(self)
        guide.exec()
        guide.deleteLater()

    def share(self):
        preferences.share()
        QToolTip.showText(
            self.share_button.mapToGlobal(self.share_button.rect().topLeft()),
            t("Посилання на tiltPing скопійовано"),
            self.share_button,
        )

    def preferences(self):
        dialog = preferences.Settings(self)
        if dialog.exec():
            if bool(dialog.theme.currentIndex()) != self.dark:
                self.change_theme()
            self.change_language(dialog.language.currentData())
        dialog.deleteLater()

    def change_language(self, lang):
        if i18n.language == lang:
            return
        draft = self.first.draft()
        tab, selection, expanded = (
            self.tabs.currentIndex(),
            self.filter.currentIndex(),
            self.analyze.isChecked(),
        )
        selected = self.table.key()
        limit = self.limit
        i18n.set_language(lang)
        if self.settings:
            self.settings.setValue("language", i18n.language)
        self.setWindowTitle("tiltPing Desktop")
        self.layout().removeWidget(self.shell)
        self.shell.hide()
        self.shell.deleteLater()
        self.build()
        if self.ident:
            self.tabs.setCurrentIndex(tab)
            self.filter.setCurrentIndex(selection)
            self.analyze.setChecked(expanded)
            self.limit = limit
            self.render()
            self.table.select_key(selected)
        else:
            self.first.restore(draft)

    def mark(self, flag):
        if key := self.table.key():
            marks.toggle(self.db, self.ident, key, flag)
            self.render()
            self.table.select_key(key)
            self.table.setFocus()
            if flag in ("ignored", "closed", "muted") and self.filter.currentIndex() == 0:
                QToolTip.showText(
                    self.filter.mapToGlobal(self.filter.rect().bottomLeft()),
                    t("Сповіщення вимкнено. Повернути можна через фільтр."),
                    self.filter,
                )

    def analyse(self):
        visible = self.analyze.isChecked()
        self.summary.setVisible(visible)
        if visible:
            self.summary.setText(history.analysis(self.db, self.ident, self.cfg))

    def export(self):
        change = self.tabs.currentIndex()
        selected = marks.FILTERS[self.filter.currentIndex()]
        name, _ = QFileDialog.getSaveFileName(
            self, t("Експорт із сайтів без Telegram"), "tiltPing.csv", "CSV (*.csv)"
        )
        if not name:
            return
        if not name.lower().endswith(".csv"):
            QMessageBox.warning(self, "CSV", t("Вибери файл з розширенням .csv."))
            return
        buffer = io.StringIO(newline="")
        history.export_csv(buffer, self.db, self.ident, change, selected)
        data = buffer.getvalue().encode("utf-8-sig")
        output = QSaveFile(name)
        if (
            not output.open(QIODevice.WriteOnly)
            or output.write(data) != len(data)
            or not output.commit()
        ):
            QMessageBox.warning(self, "CSV", t("Не вдалося записати файл."))

    def save_first(self, cfg):
        if self.ident is None:
            self.ident = core.save(self.db, cfg)
            self.reload()
            self.tabs.setCurrentIndex(0)
            self.filter.setCurrentIndex(0)

    def connect_reader(self, parent):
        if self.chats is None:
            if not telegram_scan.memory_only(self.db):
                QMessageBox.warning(
                    parent,
                    "Telegram",
                    t(
                        "Ця збірка SQLite не гарантує зберігання в пам’яті. Пошук у чатах вимкнено. Пошук на сайтах працює."
                    ),
                )
                return None
            dialog = Login(parent)
            success = dialog.exec()
            if success:
                self.chats = telegram_scan.ChatScan(self.db, dialog.reader, dialog.catalog)
                self.login.setText(t("Вийти з акаунта"))
            dialog.deleteLater()
        return self.chats.catalog if self.chats else None

    def account(self):
        if self.chats is None:
            self.connect_reader(self)
        elif confirm(
            self,
            t("Вийти з Telegram?"),
            t("Збіги з чатів зникнуть з пам’яті. Умови пошуку залишаться на ПК."),
        ):
            self.disconnect_reader()

    def disconnect_reader(self):
        if self.chats is None:
            return
        reader = self.chats.reader
        self.chats = None
        self.delivery.clear_chats()
        self.login.setText(t("Увійти в Telegram"))
        self.table.clearContents()
        self.detail.clear()
        self.summary.clear()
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

    def check_now(self):
        if not self.ident or not self.refresh.isEnabled():
            return
        if self.cfg["sources"]:
            self.runner.manual.add(self.chat_token)
        if self.chats and self.cfg.get("chats"):
            self.chats.manual.add(self.chat_token)
        self.chat_info()

    def chat_info(self):
        if not self.ident:
            return
        busy = self.runner.busy(self.chat_token) or bool(self.chats and self.chats.busy(self.chat_token))
        available = bool(self.cfg["sources"] or self.chats)
        self.refresh.setEnabled(available and not busy)
        title = (
            t("Перевіряю…")
            if busy
            else t("Перевірити зараз")
            if available
            else t("Увійди в Telegram для перевірки чатів.")
        )
        self.refresh.setToolTip(title)
        self.refresh.setAccessibleName(title)
        self.progress.setText(title if busy else "")
        self.progress.setVisible(busy)
        if not self.cfg.get("chats") or (
            self.paused and self.chats and not busy and self.chat_token not in self.chats.schedule
        ):
            self.chat_status.hide()
            return
        if self.chats is None:
            text = t("Увійди в Telegram для перевірки чатів.")
        else:
            text = self.chats.status(self.chat_token, self.paused)
            if self.cfg.get("chat_alerts") and not self.same_account():
                text += t(" · Для сповіщень підключи бота тим самим акаунтом.")
        self.chat_status.setText("Telegram · " + text)
        self.chat_status.show()

    def same_account(self):
        return (
            self.chats and self.delivery.account and self.delivery.account[1] == self.chats.catalog.owner
        )

    def test_delivery(self):
        self.delivery.queue.append(t("tiltPing · сповіщення працюють. Можна згортати вікно на ПК."))
        self.tg_status.setText(t("Тест у черзі. Перевір чат у Telegram."))

    def telegram(self):
        if self.delivery.account:
            self.delivery = Delivery()
            self.test.hide()
            self.tg.setText(t("Підключити бота"))
            self.tg_status.setText(t("Сповіщення на телефон"))
            return
        dialog = PairDialog(self)
        if dialog.exec():
            self.delivery.account = dialog.account
            self.test.show()
            self.tg.setText(t("Від’єднати бота"))
            self.tg_status.setText(t("Бот підключений до виходу"))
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
            self.filter.setCurrentIndex(0)
        dialog.deleteLater()

    def toggle(self):
        self.delivery.clear_chats(self.ident)
        core.toggle(self.db, self.ident)
        self.reload()

    def remove(self):
        if confirm(
            self,
            t("Видалити пошук?"),
            t("Пошук і його локальну історію буде видалено."),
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
            state = str(cfg["minutes"]) + t(" хв") if row["active"] else t("Пауза")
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
            t("Пошуки") + "   " + str(self.watches.count())
            if self.watches.count()
            else t("Тут з’являться збережені пошуки.")
        )
        self.add.setVisible(bool(self.watches.count()))
        self.select(self.watches.currentItem())

    def select(self, item):
        self.stack.setCurrentIndex(1 if item else 0)
        ident = item.data(Qt.UserRole) if item else None
        if ident != self.ident:
            self.limit = 100
            self.filter.blockSignals(True)
            self.filter.setCurrentIndex(0)
            self.filter.blockSignals(False)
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
        self.chat_token = (ident, row["rev"])
        self.paused = not row["active"]
        self.chat_info()
        self.heading.setText(self.heading.fontMetrics().elidedText(cfg["name"], Qt.ElideRight, 380))
        self.heading.setToolTip("<p>" + escape(cfg["name"]) + "</p>")
        self.heading.setAccessibleName(cfg["name"])
        if row["active"]:
            self.pause.update_action("pause", t("Призупинити пошук"))
        else:
            self.pause.update_action("play", t("Продовжити пошук"))
        info = "   ·   ".join(
            filter(
                None,
                (
                    t("До ") + core.price(cfg["budget_uah"]) if cfg["budget_uah"] else "",
                    t("Перевірено ") + stamp(row["checked"]) if row["checked"] else "",
                    (
                        t("Наступна перевірка ") + stamp(row["due"])
                        if row["due"] > time()
                        else t("Очікує перевірки")
                    )
                    if row["active"]
                    else t("На паузі"),
                ),
            )
        )
        if not cfg["sources"]:
            info = " · ".join(
                filter(
                    None,
                    (
                        t("До ") + core.price(cfg["budget_uah"]) if cfg["budget_uah"] else "",
                        "" if row["active"] else t("На паузі"),
                    ),
                )
            )
        self.subtitle.setText(info)
        self.subtitle.setVisible(bool(info))
        self.status.setText(i18n.status(row["status"]))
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
        selected = marks.FILTERS[self.filter.currentIndex()]
        rows = history.rows(self.db, self.ident, changes, self.limit + 1, filter_by=selected).fetchall()
        self.download.setEnabled(
            any(not row["key"].startswith("tg/") for row in rows)
            or (
                len(rows) > self.limit
                and bool(
                    history.rows(
                        self.db, self.ident, changes, 1, web_only=True, filter_by=selected
                    ).fetchone()
                )
            )
        )
        self.analyse()
        self.more.setVisible(len(rows) > self.limit)
        self.counts = []
        for tab, name, table in ((0, t("Знайдено"), "listings"), (1, t("Зміни"), "events")):
            count = self.db.execute(
                f"SELECT count(*) FROM all_{table} WHERE watch=?", (self.ident,)
            ).fetchone()[0]
            self.counts.append(count)
            self.tabs.setTabText(tab, f"{name}   {count}")
            self.tabs.setTabToolTip(tab, t("Загальна кількість до фільтрації"))
        self.table.display(rows[: self.limit], self.cfg, changes, self.dark)
        self.details()

    def details(self):
        selected = self.table.currentItem()
        state = selected.data(Qt.UserRole + 3) if selected else {}
        undo = dict(
            zip(
                marks.FLAGS,
                [
                    t("Припинити відстеження"),
                    t("Прибрати з обраного"),
                    t("Скасувати позначку про контакт"),
                    t("Знову цікаво"),
                    t("Відновити оголошення"),
                    t("Увімкнути сповіщення про цю назву"),
                ],
            )
        )
        for flag, action in self.flags.items():
            action.setEnabled(bool(state))
            active = bool(state.get(flag))
            action.setChecked(active)
            title = undo[flag] if active else action.title
            action.setToolTip(title)
            action.setAccessibleName(title)
            action.setIcon(
                icon(flag, accent(self.dark) if active else action.palette().buttonText().color().name())
            )
        self.copy.setEnabled(bool(self.table.url()))
        self.open_button.setEnabled(bool(self.table.url()))
        self.detail.setText(
            selected.data(Qt.UserRole + 1)
            if selected
            else t("За цим фільтром нічого немає.")
            if self.filter.currentIndex() or self.counts[bool(self.tabs.currentIndex())]
            else (
                t("Змін поки немає.") if self.tabs.currentIndex() else t("Збережених збігів поки немає.")
            )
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
                        self.setWindowTitle(
                            t("Оновлено") + f" · {cfg['name']} (+{len(alerts)}) — tiltPing"
                        )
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
                self.tg_status.setText(t("Не вдалося надіслати в Telegram. Перевір «Зміни» на ПК."))
            elif sent is True:
                self.tg_status.setText(t("Надіслано в Telegram · ") + stamp(time()))
        except sqlite3.Error:
            self.timer.stop()
            self.refresh.setEnabled(False)
            QMessageBox.critical(
                self,
                t("Локальна база"),
                t("Перевір вільне місце й доступ до папки. Перевірки зупинено."),
            )
