"""Local results navigation, scoped to each search and independent of polling."""

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QMenu, QWidget

from desktop import marks
from desktop.i18n import t
from desktop.ui import Action, button, label, line, show_hint


class Workspace:
    def setup_tools(self, layout):
        self.find_action = Action("find", t("Знайти серед результатів"), self.find_local)
        self.find_action.setCheckable(True)
        self.query = QLineEdit()
        self.query.setPlaceholderText(t("Пошук серед знайденого"))
        self.query.setAccessibleName(self.query.placeholderText())
        self.query.setClearButtonEnabled(True)
        self.query.setFixedHeight(34)
        self.query.textChanged.connect(self.reset_list)
        self.query.returnPressed.connect(lambda: self.table.setFocus())
        self.query.hide()
        escape = QShortcut(QKeySequence("Escape"), self.query, activated=self.close_find)
        escape.setContext(Qt.WidgetShortcut)
        layout.addWidget(self.query)

    def setup_table(self, layout):
        self.feedback = QWidget()
        self.notice = label("", "muted")
        self.undo = button(t("Скасувати"), self.undo_mark, "flat")
        bar = line(self.notice, None, self.undo)
        bar.setContentsMargins(0, 0, 0, 0)
        self.feedback.setLayout(bar)
        self.feedback.hide()
        layout.addWidget(self.feedback)
        self.undo_timer = QTimer(self.feedback)
        self.undo_timer.setSingleShot(True)
        self.undo_timer.timeout.connect(self.dismiss_notice)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_actions)
        self.table.copied.connect(
            lambda: show_hint(self.copy, t("Посилання скопійовано"), duration=1700)
        )
        star = QShortcut(QKeySequence("F"), self.table, activated=self.flags["favorite"].click)
        star.setContext(Qt.WidgetShortcut)
        if self.settings and self.settings.contains("columns"):
            self.table.horizontalHeader().restoreState(self.settings.value("columns"))

    def context_actions(self, pos):
        cell = self.table.itemAt(pos)
        if not cell:
            return
        self.table.setCurrentItem(cell)
        key = self.table.key()
        menu = QMenu(self)
        buttons = [self.open_button, self.inspect, self.copy, *self.flags.values()]
        for action in buttons:
            if action is self.flags["watching"]:
                menu.addSeparator()
            item = menu.addAction(action.icon(), action.toolTip() or action.text())
            item.setEnabled(action.isEnabled())
            item.triggered.connect(
                lambda _, b=action: b.click() if self.table.key() == key else None
            )
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def find_local(self, checked=True):
        if not self.ident:
            return
        if not checked:
            return self.close_find()
        self.query.show()
        self.find_action.setChecked(True)
        self.query.setFocus()
        self.query.selectAll()

    def close_find(self):
        self.query.clear()
        self.query.hide()
        self.find_action.setChecked(False)
        self.table.setFocus()

    def reset_filters(self):
        self.restore_view({})
        self.reset_list()

    def remember_view(self):
        if self.view_id is not None:
            state = self.view_options()
            state.pop("cfg")
            self.views[self.view_id] = state

    def restore_view(self, state):
        self.source_filter = state.get("source", "")
        self.price_filter = state.get("price_filter", "")
        self.sort = state.get("sort")
        self.descending = state.get("descending", False)
        self.columns.setChecked(bool(self.source_filter or self.price_filter))
        self.favorites.setChecked(state.get("favorites", False))
        with QSignalBlocker(self.filter), QSignalBlocker(self.query):
            self.filter.set_categories(state.get("filter_by", ("active",)))
            self.query.setText(state.get("query", ""))
        self.query.setVisible(bool(self.query.text()))
        self.find_action.setChecked(bool(self.query.text()))

    def dismiss_notice(self):
        self.feedback.hide()
        self.undo_timer.stop()
        self.pending_undo = None

    def undo_mark(self):
        if self.pending_undo:
            ident, key, snapshot = self.pending_undo
            self.dismiss_notice()
            if ident == self.ident:
                marks.restore(self.db, ident, key, snapshot)
                self.render()
                self.table.select_key(key)

    def toggle_sidebar(self):
        self.set_sidebar(not self.compact)

    def set_sidebar(self, compact):
        if compact and not self.compact and self.sidebar.width() >= 235:
            self.expanded_width = self.sidebar.width()
        self.compact = compact
        self.sidebar.setMinimumWidth(62 if compact else 245)
        self.sidebar.setMaximumWidth(62 if compact else 420)
        self.side.setContentsMargins(10 if compact else 14, 18, 10 if compact else 14, 14)
        self.collapse.update_action(
            "expand" if compact else "panel",
            t("Розгорнути панель") if compact else t("Згорнути панель"),
        )
        for widget in self.expanded_widgets:
            widget.setVisible(not compact)
        self.rail.setVisible(compact)
        for action in (self.add, self.pause, self.duplicate, self.delete):
            action.setVisible(bool(self.ident) and not compact)
        self.watches.setProperty("compact", compact)
        self.watches.viewport().update()
        width = 62 if compact else self.expanded_width
        self.splitter.setSizes([min(width, 420), max(610, self.width() - width - 3)])
        if self.settings:
            if self.ident:
                self.settings.setValue("compact", compact)

    def save_layout(self):
        if self.settings and self.ident:
            self.settings.setValue("columns", self.table.horizontalHeader().saveState())
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue(
                "sideWidth", self.expanded_width if self.compact else self.sidebar.width()
            )
            self.settings.setValue("watch", self.ident)
