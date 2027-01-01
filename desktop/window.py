import io
import json
import sqlite3
from html import escape
from time import time

from PySide6.QtCore import QIODevice, QSaveFile, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from desktop import activity, core, runner, history, i18n, marks, preferences, telegram_scan
from desktop.background import Spinner, Tray
from desktop.category_filter import CategoryFilter
from desktop.chat_dialogs import Login, end_session
from desktop.dialogs import PairDialog, SearchDialog, SearchForm
from desktop.i18n import t
from desktop.results import Results, TwoLines, stamp, interval, relative
from desktop.runner import Delivery, Runner
from desktop.ui import Action, accent, button, icon, label, line, show_hint, stylesheet


def confirm(parent, title, text):
    box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.Yes | QMessageBox.No, parent)
    box.button(QMessageBox.Yes).setText(t("Так"))
    box.button(QMessageBox.No).setText(t("Ні"))
    box.setDefaultButton(QMessageBox.No)
    result = box.exec()
    box.deleteLater()
    return result == QMessageBox.Yes


from desktop.workspace import Workspace


class Window(Workspace, QWidget):
    def __init__(self, db, settings=None):
        super().__init__()
        self.db = db
        self.tray = None
        self.stopped = False
        self.last_minute = 0
        self.runner = Runner(db)
        self.delivery = Delivery()
        self.ident = None
        self.limit = 100
        self.sort = None
        self.descending = False
        self.source_filter = ""
        self.price_filter = ""
        self.setWindowTitle("tiltPing Desktop")
        self.setObjectName("main")
        self.settings = settings
        self.views = {}
        self.view_id = None
        self.compact = False
        self.expanded_width = settings.value("sideWidth", 255, type=int) if settings else 255
        self.theme_mode = settings.value("theme", "system") if settings else "system"
        if settings and not settings.contains("theme") and settings.contains("dark"):
            self.theme_mode = "dark" if settings.value("dark", False, type=bool) else "light"
        self.dark = self.effective_theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        self.setMinimumSize(875, 530)
        self.resize(1100, 680)
        self.chats = None
        i18n.set_language(settings.value("language", "uk") if settings else "uk")
        QHBoxLayout(self).setContentsMargins(0, 0, 0, 0)
        if settings:
            if settings.contains("geometry"):
                self.restoreGeometry(settings.value("geometry"))
            self.ident = settings.value("watch", 0, type=int) or None
        self.build()
        QShortcut(QKeySequence.Find, self, activated=self.find_local)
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
        self.side = side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(11)
        self.add = Action("plus", t("Новий пошук"), self.create)
        brand = label("tiltPing", "brand")
        badge = label("BETA", "beta")
        self.collapse = Action("panel", t("Згорнути панель"), self.toggle_sidebar)
        side.addLayout(line(brand, badge, None, self.add, self.collapse))
        self.rail = QWidget()
        rail = QVBoxLayout(self.rail)
        rail.setContentsMargins(0, 0, 0, 0)
        for key, title, fn in [
            ("plus", t("Новий пошук"), self.create),
            ("plane", t("Пошук у Telegram"), self.account),
            ("bell", t("Сповіщення на телефон"), self.telegram),
            ("settings", t("Налаштування"), self.preferences),
        ]:
            rail.addWidget(Action(key, title, fn), 0, Qt.AlignHCenter)
        side.addWidget(self.rail)
        side.addSpacing(12)
        self.watches_label = label(t("Пошуки"), "muted")
        self.watches_label.setWordWrap(False)
        self.watches = QListWidget()
        self.watches.setItemDelegate(TwoLines(self.watches))
        self.watches.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.watches.setAccessibleName(t("Пошуки"))
        self.watches.currentItemChanged.connect(self.select)
        self.watches.setContextMenuPolicy(Qt.CustomContextMenu)
        self.watches.customContextMenuRequested.connect(self.search_menu)
        self.pause = Action("pause", t("Призупинити"), self.toggle)
        self.duplicate = Action("duplicate", t("Копіювати пошук"), self.copy_search)
        self.delete = Action("trash", t("Видалити пошук"), self.remove)
        side.addLayout(line(self.watches_label, None, self.pause, self.duplicate, self.delete))
        side.addWidget(self.watches, 1)
        tools = QWidget()
        lower = QVBoxLayout(tools)
        lower.setContentsMargins(0, 0, 0, 0)
        lower.setSpacing(9)
        side.addWidget(tools)
        side = lower
        self.expanded_widgets = [
            brand,
            badge,
            self.watches_label,
            self.add,
            self.pause,
            self.duplicate,
            self.delete,
            tools,
        ]
        self.login = button(t("Пошук у Telegram"), self.account, "secondary")
        side.addWidget(self.login)
        self.tg_status = label("", "muted")
        self.tg_status.hide()
        side.addWidget(self.tg_status)
        self.test = button(t("Надіслати тест"), self.test_delivery)
        self.test.hide()
        side.addWidget(self.test)
        self.tg = button(t("Сповіщення на телефон"), self.telegram)
        side.addWidget(self.tg)
        if self.chats:
            self.login.setText(t("Вийти з акаунта"))
        if self.delivery.account:
            self.test.show()
            self.tg.setText(t("Від’єднати бота"))
            self.tg_status.setText(t("Бот підключений до виходу"))
            self.tg_status.show()
        self.share_button = Action(
            "share", t("Поділитися tiltPing · скопіювати посилання на GitHub"), self.share
        )
        self.settings_button = Action("settings", t("Налаштування"), self.preferences)
        side.addWidget(QFrame(objectName="rule"))
        side.addLayout(
            line(
                self.settings_button,
                None,
                self.share_button,
                Action("info", t("Довідка"), self.help),
            )
        )
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(3)
        root.addWidget(self.splitter)
        self.splitter.addWidget(sidebar)
        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(610)
        self.splitter.addWidget(self.stack)
        self.splitter.setStretchFactor(1, 1)
        empty = QWidget()
        intro = QVBoxLayout(empty)
        intro.setContentsMargins(16, 20, 16, 18)
        self.first = SearchForm(connect_reader=self.connect_reader)
        self.first.setFixedWidth(510)
        self.first.saved.connect(self.save_first)
        intro.addWidget(self.first, 1, Qt.AlignHCenter)
        self.first.terms.setFocus()
        self.stack.addWidget(empty)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 21, 22, 16)
        layout.setSpacing(11)
        self.heading = label("", "heading")
        self.heading.setWordWrap(False)
        self.heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.refresh = Action("refresh", t("Перевірити зараз"), self.check_now)
        self.progress = label("", "muted")
        self.busy_bar = Spinner()
        self.stop_button = Action("closed", t("Зупинити перевірку"), self.cancel_scan)
        self.stop_button.hide()
        self.edit_action = Action("edit", t("Редагувати пошук"), self.edit)
        self.busy_bar.setAccessibleName(t("Перевіряю…"))
        self.busy_bar.hide()
        heading = line(
            self.heading,
            self.busy_bar,
            self.progress,
            self.refresh,
            self.stop_button,
            self.edit_action,
        )
        heading.setStretch(0, 1)
        layout.addLayout(heading)
        self.subtitle = label("", "muted")
        self.status = label("", "warning")
        layout.addWidget(self.subtitle)
        self.status_help = button(t("Повідомити про проблему ↗"), self.report_issue, "flat")
        self.status_help.hide()
        layout.addLayout(line(self.status, self.status_help, None))
        self.chat_status = label("", "muted")
        layout.addWidget(self.chat_status)
        self.rate_note = label("", "muted")
        self.rate_note.hide()
        layout.addWidget(self.rate_note)
        self.setup_tools(layout)
        heading.insertWidget(1, self.find_action)
        self.tabs = QTabBar()
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setDrawBase(False)
        self.counts = [0, 0]
        self.tabs.addTab(t("Знайдено"))
        self.tabs.addTab(t("Зміни"))
        self.tabs.currentChanged.connect(self.reset_list)
        self.filter = CategoryFilter()
        self.filter.categories_changed.connect(self.reset_list)
        self.analyze = Action("chart", t("Аналіз усіх збережених цін цього пошуку"), self.analyse)
        self.analyze.setCheckable(True)
        self.download = Action(
            "export", t("Експорт CSV · лише OLX і Prom за поточним фільтром"), self.export
        )
        self.favorites = Action("favorite", t("Лише обране"), self.reset_list)
        self.favorites.setCheckable(True)
        self.columns = Action("filter", t("Фільтри джерела й ціни"), self.column_filters)
        self.columns.setCheckable(True)
        layout.addLayout(
            line(
                self.tabs,
                self.favorites,
                None,
                self.filter,
                self.columns,
                self.analyze,
                self.download,
            )
        )
        self.filter_note = label("", "muted")
        self.clear_filters = button(t("Скинути фільтри"), self.reset_filters, "flat")
        self.read_all = button(t("Позначити всі як переглянуті"), self.read_search, "flat")
        layout.addLayout(line(self.filter_note, None, self.read_all, self.clear_filters))
        self.summary = label("", "summary")
        self.summary.setToolTip(
            t("Усі ціни пошуку без групових і невідомих. Враховує також повтори й закриті позиції.")
        )
        self.summary.hide()
        layout.addWidget(self.summary)
        self.table = Results()
        self.table.itemSelectionChanged.connect(self.details)
        self.table.cellClicked.connect(self.read_selected)
        self.table.opened.connect(self.read_selected)
        header = self.table.horizontalHeader()
        header.sectionClicked.connect(self.sort_column)
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(
            lambda point: self.column_filters(point=header.mapToGlobal(point))
        )
        self.result_stack = QStackedWidget()
        self.result_stack.addWidget(self.table)
        empty_results = QWidget()
        empty_layout = QVBoxLayout(empty_results)
        empty_layout.setAlignment(Qt.AlignCenter)
        self.empty_title = label("", "heading")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_hint = label("", "muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_retry = button(t("Перевірити зараз"), self.check_now, "secondary")
        self.empty_support = button(t("Повідомити про проблему ↗"), self.report_issue, "flat")
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_hint)
        empty_layout.addLayout(line(None, self.empty_retry, self.empty_support, None))
        self.result_stack.addWidget(empty_results)
        layout.addWidget(self.result_stack, 1)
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
        self.inspect = Action("history", t("Деталі та історія ціни"), self.show_listing)
        self.setup_table(layout)
        self.more.setObjectName("flat")
        self.more.setToolTip(self.more.text())
        self.more.setText(t("Ще"))
        self.more.setFixedWidth(46)
        layout.addLayout(
            line(*self.flags.values(), None, self.more, self.inspect, self.copy, self.open_button)
        )
        self.stack.addWidget(page)
        self.apply_theme()
        self.reload()
        self.set_sidebar(
            self.settings.value("compact", False, type=bool) if self.settings else False
        )

    def apply_theme(self):
        self.login.setIcon(icon("plane", accent(self.dark)))
        self.tg.setIcon(icon("bell", accent(self.dark)))
        self.setStyleSheet(stylesheet(self.dark))
        for action in self.findChildren(Action):
            action.ensurePolished()
            action.update_action(action.name, action.accessibleName())

    def effective_theme(self):
        return (
            QApplication.styleHints().colorScheme() == Qt.Dark
            if self.theme_mode == "system"
            else self.theme_mode == "dark"
        )

    def system_theme_changed(self):
        if self.theme_mode == "system":
            self.set_theme("system")

    def set_theme(self, mode):
        self.theme_mode = mode
        self.dark = self.effective_theme()
        self.apply_theme()
        if self.settings:
            self.settings.setValue("theme", mode)
        self.render()

    def change_theme(self):
        self.set_theme("light" if self.dark else "dark")

    def report_issue(self):
        QDesktopServices.openUrl(QUrl(preferences.ISSUES))

    def clear_local(self, reset):
        title = t("Видалити всі локальні дані?") if reset else t("Очистити зібрані результати?")
        text = (
            t(
                "Пошуки, історію й позначки буде видалено без відновлення. Налаштування скинуться, Telegram і бот від’єднаються. Надіслані повідомлення, CSV та резервні копії залишаться."
            )
            if reset
            else t(
                "Поточні результати зникнуть. Пошуки, історія змін і позначки залишаться. Після наступного збору видача з’явиться знову."
            )
        )
        if not confirm(self, title, text):
            return False
        try:
            core.clear_data(self.db, reset=reset)
        except sqlite3.Error:
            QMessageBox.warning(self, title, t("Не вдалося очистити локальну базу."))
            return False
        self.runner.clear()
        self.dismiss_notice()
        if self.tray:
            self.tray.destination = None
        self.delivery.queue.clear()
        if self.chats:
            self.chats.clear()
        if reset:
            self.views.clear()
            self.view_id = None
            self.dismiss_notice()
            self.set_sidebar(False)
            self.ident = None
            self.sort = None
            self.source_filter = self.price_filter = ""
            self.favorites.setChecked(False)
            self.columns.setChecked(False)
            self.delivery = Delivery()
            self.disconnect_reader()
            self.tg.setText(t("Сповіщення на телефон"))
            self.test.hide()
            self.tg_status.hide()
            self.set_theme("system")
            self.change_language("uk")
            if self.settings:
                self.settings.clear()
                self.settings.sync()
                if self.settings.status() != self.settings.Status.NoError:
                    QMessageBox.warning(
                        self,
                        title,
                        t("Історію видалено, але не вдалося очистити файл налаштувань."),
                    )
        self.setWindowTitle("tiltPing Desktop")
        self.reload()
        if not self.timer.isActive():
            self.timer.start(700)
        return True

    def welcome(self):
        from desktop.welcome import Welcome

        dialog = Welcome(self)
        dialog.exec()
        dialog.deleteLater()
        if self.settings:
            self.settings.setValue("introduced", True)
        if not self.ident:
            self.first.terms.setFocus()

    def help(self):
        guide = preferences.Guide(self)
        guide.exec()
        guide.deleteLater()

    def share(self):
        preferences.share()
        show_hint(
            self.share_button,
            t("Посилання на tiltPing скопійовано"),
            duration=2200,
        )

    def preferences(self):
        dialog = preferences.Settings(self)
        if dialog.exec() and not dialog.reset_done:
            self.set_theme(dialog.theme.currentData())
            self.change_language(dialog.language.currentData())
        dialog.deleteLater()

    def change_language(self, lang):
        if i18n.language == lang:
            return
        self.save_layout()
        query = self.query.text()
        draft = self.first.draft()
        tab, selection, expanded = (
            self.tabs.currentIndex(),
            self.filter.categories,
            self.analyze.isChecked(),
        )
        selected = self.table.key()
        limit = self.limit
        favorites = self.favorites.isChecked()
        i18n.set_language(lang)
        if self.settings:
            self.settings.setValue("language", i18n.language)
        self.setWindowTitle("tiltPing Desktop")
        self.layout().removeWidget(self.shell)
        self.shell.hide()
        self.shell.deleteLater()
        self.build()
        if self.ident:
            self.query.setText(query)
            if query:
                self.find_local()
            self.tabs.setCurrentIndex(tab)
            self.filter.set_categories(selection)
            self.analyze.setChecked(expanded)
            self.favorites.setChecked(favorites)
            self.limit = limit
            self.render()
            self.table.select_key(selected)
        else:
            self.first.restore(draft)

    def show_listing(self):
        from desktop.listing import Listing

        if key := self.table.key():
            self.read_selected()
            dialog = Listing(self, self.ident, key)
            dialog.exec()
            dialog.deleteLater()

    def update_counts(self):
        counts = dict(
            self.db.execute("""SELECT o.watch,count(*) FROM all_observations o
            JOIN all_listings l USING(watch,key) WHERE unread=1 GROUP BY o.watch""")
        )
        for i in range(self.watches.count()):
            item = self.watches.item(i)
            item.setData(Qt.UserRole + 7, counts.get(item.data(Qt.UserRole), 0))
        self.read_all.setVisible(bool(counts.get(self.ident)))

    def read_search(self):
        activity.read(self.db, self.ident)
        self.render()

    def read_selected(self, *args):
        if not self.ident or self.table.currentRow() < 0:
            return
        cell = self.table.item(self.table.currentRow(), 0)
        if not cell or not cell.data(Qt.UserRole + 7):
            return
        key = self.table.key()
        activity.read(self.db, self.ident, key)
        for i in range(self.table.rowCount()):
            title = self.table.item(i, 0)
            if title.data(Qt.UserRole)[3] == key:
                title.setData(Qt.UserRole + 7, 0)
                title.setData(Qt.AccessibleTextRole, title.text())
        self.update_counts()

    def mark(self, flag):
        if key := self.table.key():
            state = self.table.currentItem().data(Qt.UserRole + 3)
            if (
                flag == "watching"
                and state[flag]
                and not confirm(
                    self,
                    t("Припинити відстеження?"),
                    t("Оголошення більше не буде закріплене вгорі."),
                )
            ):
                self.details()
                return
            self.dismiss_notice()
            if flag in ("ignored", "closed", "muted") and not state[flag]:
                self.pending_undo = self.ident, key, marks.snapshot(self.db, self.ident, key, flag)
                self.notice.setText(
                    t("Сповіщення про цю назву вимкнено.")
                    if flag == "muted"
                    else t("Оголошення приховано з основного списку.")
                )
                self.feedback.show()
                self.undo_timer.start(6500)
            activity.read(self.db, self.ident, key)
            marks.toggle(self.db, self.ident, key, flag)
            self.render()
            self.table.select_key(key)
            self.table.setFocus()

    def analyse(self):
        visible = self.analyze.isChecked()
        self.summary.setVisible(visible)
        if visible:
            self.summary.setText(
                t("Увесь пошук") + "   ·   " + history.analysis(self.db, self.ident, self.cfg)
            )

    def export(self):
        change = self.tabs.currentIndex()
        name, _ = QFileDialog.getSaveFileName(
            self, t("Експорт із сайтів без Telegram"), "tiltPing.csv", "CSV (*.csv)"
        )
        if not name:
            return
        if not name.lower().endswith(".csv"):
            QMessageBox.warning(self, "CSV", t("Вибери файл з розширенням .csv."))
            return
        buffer = io.StringIO(newline="")
        history.export_csv(buffer, self.db, self.ident, change, **self.view_options())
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
            self.filter.set_categories(("active",))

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
        self.dismiss_notice()
        reader = self.chats.reader
        self.chats = None
        self.delivery.clear_chats()
        self.login.setText(t("Пошук у Telegram"))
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

    def enable_tray(self):
        if self.settings and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = Tray(self)

    def cancel_scan(self):
        if self.busy_bar.isHidden() or not self.ident:
            return
        with self.db:
            self.db.execute(
                "UPDATE watches SET rev=rev+1,due=? WHERE id=?",
                (int(time()) + self.cfg["minutes"] * 60, self.ident),
            )
        old = self.chat_token
        self.runner.manual.discard(old)
        if self.chats:
            self.chats.manual.discard(old)
            self.chats.schedule[(old[0], old[1] + 1)] = (0, int(time()) + self.cfg["minutes"] * 60)
        self.reload()
        show_hint(self.refresh, t("Перевірку скасовано"), duration=2200)

    def shutdown(self):
        if self.stopped:
            return
        self.stopped = True
        if self.tray:
            self.tray.hide()
        self.save_layout()
        self.timer.stop()
        self.delivery = Delivery()
        self.disconnect_reader()

    def closeEvent(self, event):
        if self.tray and not self.tray.exiting and self.ident and self.tray.isSystemTrayAvailable():
            mode = self.tray.close_choice()
            if mode != "quit":
                event.ignore()
                if mode == "hide":
                    self.save_layout()
                    self.hide()
                return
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
        busy = self.runner.busy(self.chat_token) or bool(
            self.chats and self.chats.busy(self.chat_token)
        )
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
        self.stop_button.setVisible(busy)
        self.edit_action.setEnabled(not busy)
        if (
            busy
            and self.runner.pending
            and self.runner.pending[0] in self.runner.jobs.get(self.chat_token, ())
        ):
            title += " " + core.SOURCES[self.runner.pending[0][0]]
        self.progress.setText(title if busy else "")
        self.progress.setVisible(busy)
        self.busy_bar.setVisible(busy)
        self.empty_retry.setEnabled(available and not busy)
        self.update_empty()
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
            self.chats
            and self.delivery.account
            and self.delivery.account[1] == self.chats.catalog.owner
        )

    def test_delivery(self):
        if self.delivery.pending or self.delivery.queue:
            return
        self.delivery.queue.append(t("tiltPing · сповіщення працюють. Можна згортати вікно на ПК."))
        self.tg_status.setText(t("Тест у черзі. Перевір чат у Telegram."))

    def telegram(self):
        if self.delivery.account:
            self.delivery = Delivery()
            self.test.hide()
            self.tg.setText(t("Сповіщення на телефон"))
            self.tg_status.hide()
            return
        dialog = PairDialog(self)
        if dialog.exec():
            self.delivery.account = dialog.account
            self.test.show()
            self.tg.setText(t("Від’єднати бота"))
            self.tg_status.setText(t("Бот підключений до виходу"))
            self.tg_status.show()
        dialog.token.clear()
        dialog.deleteLater()

    def search_menu(self, point):
        item = self.watches.itemAt(point)
        if not item:
            return
        self.watches.setCurrentItem(item)
        menu = QMenu(self)
        for action in (self.edit_action, self.pause, self.duplicate, self.delete):
            option = menu.addAction(action.icon(), action.toolTip())
            option.setEnabled(action.isEnabled())
            option.triggered.connect(action.click)
        menu.exec(self.watches.viewport().mapToGlobal(point))
        menu.deleteLater()

    def create(self):
        self.configure(None)

    def edit(self):
        self.configure(self.ident)

    def copy_search(self):
        self.configure(None, copying=True)

    def configure(self, ident, *, copying=False):
        dialog = (
            SearchDialog(self, self.cfg, copying=True)
            if copying
            else SearchDialog(self, self.cfg if ident else None)
        )
        if dialog.exec():
            if ident:
                self.delivery.clear_chats(ident)
            if copying and dialog.cfg["name"] == self.cfg["name"]:
                dialog.cfg["name"] += " · " + t("Копія")
            self.ident = core.save(self.db, dialog.cfg, ident)
            self.limit = 100
            self.reload()
            self.tabs.setCurrentIndex(0)
            self.filter.set_categories(("active",))
        dialog.deleteLater()

    def toggle(self):
        self.pause.setEnabled(False)
        QTimer.singleShot(350, self.pause, lambda: self.pause.setEnabled(True))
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
            self.views.pop(self.ident, None)
            self.view_id = None
            self.reload()

    def reload(self):
        self.watches.blockSignals(True)
        self.watches.clear()
        current = 0
        for i, row in enumerate(self.db.execute("SELECT * FROM watches ORDER BY id")):
            cfg = json.loads(row["cfg"])
            state = interval(cfg["minutes"]) if row["active"] else t("Пауза")
            sources = " + ".join(core.SOURCES[s] for s in cfg["sources"])
            if cfg.get("chats"):
                sources = (sources + " + " if sources else "") + "TG"
            item = QListWidgetItem(f"{cfg['name']}\n{sources}  ·  {state}")
            item.setData(Qt.UserRole, row["id"])
            item.setToolTip(item.text())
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
        self.add.setVisible(bool(self.watches.count()) and not self.compact)
        self.select(self.watches.currentItem())

    def select(self, item):
        self.stack.setCurrentIndex(1 if item else 0)
        for action in (self.pause, self.duplicate, self.delete):
            action.setVisible(bool(item) and not self.compact)
        ident = item.data(Qt.UserRole) if item else None
        if ident != self.view_id:
            self.remember_view()
            self.dismiss_notice()
            self.limit = 100
            self.view_id = ident
            self.restore_view(self.views.get(ident, {}))
        self.ident = ident
        if not ident:
            self.table.setRowCount(0)
            self.detail.clear()
            for field in self.first.errors:
                field.clear()
                self.first.errors[field].clear()
            self.first.message.clear()
            self.first.reset_chats()
            self.first.alias.clear()
            for key, check in self.first.notify.items():
                check.setChecked(key in ("new", "drop"))
            self.first.alert_button.setChecked(False)
            self.first.sync_alerts()
            self.first.strict.setChecked(False)
            self.first.advanced.setChecked(False)
            self.first.expand()
            self.first.sources["olx"].setChecked(True)
            self.first.sources["prom"].setChecked(False)
            self.first.interval.setValue(15)
            self.first.terms.setFocus()
            return
        row = self.db.execute("SELECT * FROM watches WHERE id=?", (ident,)).fetchone()
        self.cfg = cfg = json.loads(row["cfg"])
        self.chat_token = (ident, row["rev"])
        self.paused = not row["active"]
        self.heading.setText(self.heading.fontMetrics().elidedText(cfg["name"], Qt.ElideRight, 380))
        self.heading.setToolTip("<p>" + escape(cfg["name"]) + "</p>")
        self.heading.setAccessibleName(cfg["name"])
        if row["active"]:
            self.pause.update_action("pause", t("Призупинити пошук"))
        else:
            self.pause.update_action("play", t("Продовжити пошук"))
        self.update_scan_info(row)
        self.status.setText(i18n.status(row["status"]))
        self.status.setVisible(bool(self.status.text()))
        self.status_help.setVisible(bool(self.status.text()))
        self.render()
        self.chat_info()

    def update_scan_info(self, row):
        parts = [core.budget_label(self.cfg)]
        if not self.cfg["sources"]:
            if not row["active"]:
                parts.append(t("На паузі"))
            self.subtitle.setText(" · ".join(filter(None, parts)))
            self.subtitle.setToolTip("")
            self.subtitle.setVisible(bool(self.subtitle.text()))
            return
        self.subtitle.show()
        checked = {}
        for entry in self.db.execute(
            "SELECT * FROM checks WHERE watch=? ORDER BY site", (self.ident,)
        ):
            success = entry["success"]
            if success:
                stale = time() - success > self.cfg["minutes"] * 120
                state = (t("Застарілі дані") + " " if stale else "") + relative(success)
                checked.setdefault(state, []).append(core.SOURCES[entry["site"]])
        for state, sources in checked.items():
            parts.append(" + ".join(sources) + "  " + state)
        if not row["active"]:
            parts.append(t("На паузі"))
        elif row["due"] > time():
            parts.append(t("Наступна перевірка ") + stamp(row["due"]))
        else:
            parts.append(t("Очікує перевірки"))
        self.subtitle.setText("   ·   ".join(filter(None, parts)))
        self.subtitle.setToolTip(
            t("Остання спроба · {time}", time=stamp(row["checked"])) if row["checked"] else ""
        )

    def extend(self):
        self.limit += 100
        self.render()

    def reset_list(self):
        self.limit = 100
        self.render()

    def view_options(self):
        return {
            "cfg": self.cfg,
            "query": self.query.text(),
            "filter_by": self.filter.categories,
            "source": self.source_filter,
            "price_filter": self.price_filter,
            "favorites": self.favorites.isChecked(),
            "sort": self.sort,
            "descending": self.descending,
        }

    def sort_column(self, section):
        key = history.SORTS[section]
        self.descending = not self.descending if key == self.sort else key == "stamp"
        self.sort = key
        self.reset_list()

    def column_filters(self, _checked=False, *, point=None):
        menu = QMenu(self)
        for title, field, options in (
            (t("Джерело"), "source_filter", {"": t("Усі"), **core.SOURCES}),
            (
                t("Ціна"),
                "price_filter",
                {
                    "": t("Усі"),
                    "within": t("У бюджеті"),
                    "below": t("Нижче бюджету"),
                    "above": t("Вище бюджету"),
                    "unknown": t("Ціна невідома"),
                },
            ),
        ):
            group = menu.addMenu(title)
            for key, title in options.items():
                action = group.addAction(title)
                action.setCheckable(True)
                action.setChecked(getattr(self, field) == key)
                action.setData((field, key))
        default = menu.addAction(t("Початкове сортування"))
        action = menu.exec(point or self.columns.mapToGlobal(self.columns.rect().bottomLeft()))
        if action == default:
            self.sort = None
            self.reset_list()
        elif action and action.data():
            field, key = action.data()
            setattr(self, field, key)
            self.reset_list()
        self.columns.setChecked(bool(self.source_filter or self.price_filter))

    def update_empty(self):
        if not self.ident or self.table.rowCount():
            return
        busy = not self.busy_bar.isHidden()
        change = self.tabs.currentIndex()
        problem = bool(self.status.text() or self.chats and self.chat_token in self.chats.problem)
        filtered = bool(
            self.source_filter
            or self.query.text()
            or self.price_filter
            or self.favorites.isChecked()
            or self.counts[bool(change)]
            or self.filter.categories not in (("active",), ("all",))
        )
        if busy:
            title, hint = t("Перевіряю джерела"), t("Перший успішний збір проходить без сповіщень.")
        elif problem:
            title, hint = (
                t("Не вдалося оновити"),
                t("Перевір з’єднання. Якщо збій повторюється, опиши проблему на GitHub."),
            )
        elif filtered:
            title, hint = (
                t("За цими фільтрами порожньо"),
                t("Зміни фільтри або вимкни «Показувати лише в бюджеті» в налаштуваннях пошуку.")
                if self.cfg.get("strict_budget")
                else t("Зміни фільтри або покажи всі оголошення."),
            )
        elif change:
            title, hint = (
                t("Змін поки немає."),
                t("Тут з’являться нові збіги та зміни цін після першої перевірки."),
            )
        else:
            title, hint = t("Збігів поки немає"), t("Перевір пошук або спробуй іншу назву.")
        self.empty_title.setText(title)
        self.empty_hint.setText(hint)
        self.empty_support.setVisible(problem and not busy)
        self.empty_retry.setVisible(not busy and not filtered)

    def render(self):
        if not self.ident:
            return
        changes = self.tabs.currentIndex()
        rows = history.rows(
            self.db, self.ident, changes, self.limit + 1, **self.view_options()
        ).fetchall()
        self.download.setEnabled(
            any(not row["key"].startswith("tg/") for row in rows)
            or (
                len(rows) > self.limit
                and bool(
                    history.rows(
                        self.db,
                        self.ident,
                        changes,
                        1,
                        web_only=True,
                        **self.view_options(),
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
        total = self.counts[bool(changes)]
        matching = (
            history.rows(self.db, self.ident, changes, count_only=True, **self.view_options())
            if len(rows) > self.limit
            else len(rows)
        )
        filtered = bool(
            self.source_filter
            or self.price_filter
            or self.query.text()
            or self.favorites.isChecked()
            or self.filter.categories != ("active",)
            or matching < total
        )
        self.filter_note.setVisible(filtered)
        self.clear_filters.setVisible(
            filtered
            and bool(
                self.query.text()
                or self.favorites.isChecked()
                or self.price_filter
                or self.source_filter
                or self.filter.categories != ("active",)
            )
        )
        self.filter_note.setText(t("За фільтром {n} із {total}", n=matching, total=total))
        self.table.display(rows[: self.limit], self.cfg, changes, self.dark, self.db.rates)
        foreign = self.db.execute(
            "SELECT 1 FROM "
            + ("all_events" if changes else "all_listings")
            + " WHERE watch=? AND currency!='UAH' AND price>0 LIMIT 1",
            (self.ident,),
        ).fetchone()
        self.rate_note.setVisible(bool(foreign))
        if foreign:
            rates = self.db.rates
            self.rate_note.setText(
                t(
                    "Бюджет і сортування · орієнтовно за курсом НБУ на {day}",
                    day=rates.day.strftime("%d.%m.%Y"),
                )
                if rates.usable()
                else t("Курс НБУ недоступний. Валютні ціни поза розрахунком бюджету.")
            )
        self.update_counts()
        header = self.table.horizontalHeader()
        header.setSortIndicatorShown(self.sort is not None)
        if self.sort is not None:
            header.setSortIndicator(
                history.SORTS.index(self.sort),
                Qt.DescendingOrder if self.descending else Qt.AscendingOrder,
            )
        self.result_stack.setCurrentIndex(0 if rows else 1)
        self.update_empty()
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
                icon(
                    flag,
                    accent(self.dark) if active else action.palette().buttonText().color().name(),
                )
            )
        self.inspect.setEnabled(bool(selected))
        self.copy.setEnabled(bool(self.table.url()))
        self.open_button.setEnabled(bool(self.table.url()))
        self.detail.setText(
            selected.data(Qt.UserRole + 1)
            if selected
            else t("За цим фільтром нічого немає.")
            if self.filter.categories != ("active",) or self.counts[bool(self.tabs.currentIndex())]
            else (
                t("Змін поки немає.")
                if self.tabs.currentIndex()
                else t("Збережених збігів поки немає.")
            )
        )
        self.detail.setVisible(bool(selected and self.detail.text()))

    def tick(self):
        try:
            now = int(time())
            minute = now // 60
            rates = self.db.rates
            if rates.pending or minute != self.last_minute:
                previous = (rates.day, rates.usable())
                rates.set_date(now)
                if rates.pending or (
                    self.ident
                    and rates.day != rates.today
                    and now >= rates.retry
                    and self.db.execute(
                        """SELECT 1 FROM all_listings JOIN watches ON watch=watches.id
                           WHERE currency!='UAH' AND price>0 AND active=1 LIMIT 1"""
                    ).fetchone()
                ):
                    rates.ready(self.db, now, runner.background)
                if previous != (rates.day, rates.usable()):
                    self.render()
            if self.ident and minute != self.last_minute:
                self.last_minute = minute
                row = self.db.execute("SELECT * FROM watches WHERE id=?", (self.ident,)).fetchone()
                if row:
                    self.update_scan_info(row)
                for i in range(self.table.rowCount()):
                    cell = self.table.item(i, 3)
                    if cell and cell.data(Qt.UserRole + 6):
                        cell.setText(relative(cell.data(Qt.UserRole + 6)))
            reports = self.runner.tick(int(time()))
            if reports:
                for ident, alerts in reports.items():
                    if alerts:
                        row = self.db.execute(
                            "SELECT cfg FROM watches WHERE id=?", (ident,)
                        ).fetchone()
                        cfg = json.loads(row[0])
                        QApplication.alert(self, 5000)
                        if self.tray:
                            self.tray.notify(ident, alerts)
                        self.setWindowTitle(
                            t("Оновлено") + f" · {cfg['name']} (+{len(alerts)}) — tiltPing"
                        )
                        if self.delivery.account:
                            self.delivery.enqueue_web(ident, core.summaries(cfg, alerts))
                self.update_counts()
                if self.ident in reports:
                    self.select(self.watches.currentItem())
            if self.chats:
                updates = self.chats.tick(int(time()))
                for ident, (alerts, notify) in updates.items():
                    if alerts:
                        QApplication.alert(self, 5000)
                        if self.tray:
                            self.tray.notify(ident, alerts, chat=True)
                        if notify and self.same_account():
                            self.delivery.enqueue_chats(ident, telegram_scan.phone_messages(alerts))
                if updates:
                    self.update_counts()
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
