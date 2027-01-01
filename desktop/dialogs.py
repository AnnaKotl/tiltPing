import secrets
from time import monotonic

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import searches
from desktop import core, network
from desktop.chat_dialogs import FolderBox, Picker
from desktop.i18n import t
from desktop.runner import background
from desktop.ui import button, label, line


class IntervalBox(FolderBox):
    presets = (
        (15, "15 хв"),
        (30, "30 хв"),
        (60, "1 година"),
        (180, "3 години"),
        (360, "6 годин"),
        (720, "12 годин"),
        (1440, "1 доба"),
        (10080, "7 діб"),
    )

    def __init__(self, value):
        super().__init__()
        self.minimum = 3
        for minutes, title in self.presets:
            self.addItem(t(title), minutes)
        self.setValue(value)

    def value(self):
        return self.currentData()

    def setValue(self, value):
        value = max(self.minimum, value)
        if self.findData(value) == -1:
            self.addItem(t("{n} хв · збережений інтервал", n=value), value)
        self.setCurrentIndex(self.findData(value))

    def set_minimum(self, value):
        self.minimum = value
        self.setValue(self.value())
        for index in range(self.count()):
            self.model().item(index).setEnabled(self.itemData(index) >= value)


class SearchForm(QWidget):
    saved = Signal(dict)

    def __init__(self, cfg=None, cancel=None, connect_reader=None, *, copying=False):
        super().__init__()
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        frame = QVBoxLayout(self)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(8)
        body = QWidget()
        body.setObjectName("searchBody")
        body.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        box = QVBoxLayout(body)
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        scroll.setMinimumHeight(225)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        frame.addWidget(scroll, 1)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        info = button(t("Як працюють фільтри"), self.explain, "flat")
        self.tip = t(
            "До шести варіантів назви через кому. На сайти йдуть перші два різні запити. У локальній перевірці регістр, пробіли й розділові знаки не впливають на збіг."
        )
        info.setToolTip(self.tip)
        box.addLayout(
            line(
                label(
                    t("Копія пошуку")
                    if copying
                    else t("Редагувати пошук")
                    if cfg
                    else t("Новий пошук"),
                    "heading",
                ),
                None,
                info,
            )
        )
        box.addSpacing(5)
        cfg = cfg or {}
        self.errors = {}
        self.terms = self.field(
            box, t("Назва товару"), ", ".join(cfg.get("any", [])), t("Наприклад, iPhone 17 Pro")
        )
        box.addWidget(
            label(
                t("Варіанти через кому. Регістр і пробіли для локального збігу не важливі."),
                "muted",
            )
        )
        box.addSpacing(6)
        fields = QHBoxLayout()
        fields.setSpacing(18)
        box.addLayout(fields)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(5)
        right.setSpacing(5)
        fields.addLayout(left, 1)
        fields.addLayout(right, 1)
        ranges = QHBoxLayout()
        left.addWidget(label(t("Бюджет, грн"), "section"))
        left.addLayout(ranges)
        low, high = QVBoxLayout(), QVBoxLayout()
        low.setSpacing(3)
        high.setSpacing(3)
        ranges.addLayout(low, 1)
        ranges.addLayout(high, 1)
        self.minimum_price = self.field(
            low, t("Від, грн"), str(cfg.get("minimum_uah") or ""), t("Від")
        )
        self.budget = self.field(high, t("До, грн"), str(cfg.get("budget_uah") or ""), t("До"))
        self.strict = QCheckBox(t("Строгий бюджет"))
        self.strict.setChecked(bool(cfg.get("strict_budget")))
        self.strict.setToolTip(t("Показує й сповіщає лише про відомі ціни в заданих межах."))
        left.addWidget(self.strict)
        self.terms.setToolTip(self.tip)
        self.interval = IntervalBox(cfg.get("minutes", 15))
        self.interval.setFixedHeight(40)
        self.interval.setAccessibleName(t("Інтервал перевірок"))
        right.addWidget(label(t("Інтервал перевірок"), "section"))
        right.addSpacing(left.itemAt(0).widget().sizeHint().height() + 1)
        right.addWidget(self.interval)
        right.addStretch()
        self.filters = QWidget()
        filters_box = QVBoxLayout(self.filters)
        filters_box.setContentsMargins(0, 0, 0, 0)
        fields = QHBoxLayout()
        fields.setSpacing(18)
        filters_box.addLayout(fields)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(5)
        right.setSpacing(5)
        fields.addLayout(left, 1)
        fields.addLayout(right, 1)
        self.require = self.field(
            left, t("Додаткові слова"), ", ".join(cfg.get("require", [])), t("Будь-яке зі списку")
        )
        self.exclude = self.field(
            right, t("Виключити"), ", ".join(cfg.get("exclude", [])), t("Чохол, запчастини")
        )
        filters_box.addWidget(
            label(
                t(
                    "Через кому. Достатньо одного додаткового збігу. Будь-який виключений збіг відсікає оголошення."
                ),
                "muted",
            )
        )
        self.advanced = button(t("+   Фільтри за словами"), self.expand, "flat")
        self.advanced.setCheckable(True)
        self.advanced.setChecked(bool(cfg.get("require") or cfg.get("exclude")))
        self.expand()
        box.addSpacing(4)
        box.addWidget(label(t("Джерела"), "section"))
        self.sources = {key: QCheckBox(title) for key, title in core.WEB.items()}
        for key, check in self.sources.items():
            check.setChecked(key in cfg.get("sources", ["olx"]))
        self.sources["prom"].toggled.connect(self.minimum)
        self.minimum()
        self.connect_reader = connect_reader
        self.chats = cfg.get("chats", [])
        self.chat_alerts = cfg.get("chat_alerts", False)
        self.choose = button(t("Telegram…"), self.pick)
        self.clear_chats = button(t("Прибрати"), self.reset_chats)
        self.choose.setToolTip(t("Вибрати папки, канали й групи для цього пошуку"))
        self.destination = label("", "muted")
        for check in self.sources.values():
            check.toggled.connect(self.update_chats)
        self.update_chats()
        box.addLayout(line(*self.sources.values(), self.choose, self.clear_chats, None))
        box.addWidget(self.destination)
        box.addLayout(line(self.advanced, None))
        box.addWidget(self.filters)
        self.message = label("", "warning")
        self.message.setFixedHeight(17)
        self.terms.setFocus()
        frame.addWidget(self.message)
        ok = button(
            t("Створити копію") if copying else t("Зберегти") if cfg else t("Почати пошук"),
            self.submit,
            "primary",
        )
        ok.setDefault(False)
        frame.addLayout(line(None, button(t("Скасувати"), cancel), ok) if cancel else line(ok))
        for field in self.errors:
            field.returnPressed.connect(self.submit)
            field.textEdited.connect(lambda _, f=field: self.errors[f].clear())
        self.setTabOrder(self.interval, self.strict)
        self.setTabOrder(self.strict, self.sources["olx"])
        self.setTabOrder(self.clear_chats, self.advanced)
        self.setTabOrder(self.advanced, self.require)
        self.setTabOrder(self.require, self.exclude)

    def explain(self):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(self, t("Як працюють фільтри"), self.tip)

    def expand(self):
        shown = self.advanced.isChecked()
        self.filters.setVisible(shown)
        self.advanced.setText(t("−   Фільтри за словами") if shown else t("+   Фільтри за словами"))
        if not shown and (self.require.text() or self.exclude.text()):
            self.advanced.setText(t("+   Фільтри за словами · активні"))

    def draft(self):
        return (
            [field.text() for field in self.errors],
            self.interval.value(),
            [key for key, check in self.sources.items() if check.isChecked()],
            self.chats,
            self.chat_alerts,
            self.advanced.isChecked(),
            self.strict.isChecked(),
        )

    def restore(self, draft):
        fields, minutes, sites, self.chats, self.chat_alerts, expanded, strict = draft
        for field, text in zip(self.errors, fields):
            field.setText(text)
        for key, check in self.sources.items():
            check.setChecked(key in sites)
        self.interval.setValue(minutes)
        self.strict.setChecked(strict)
        self.advanced.setChecked(expanded)
        self.expand()
        self.update_chats()

    def update_chats(self):
        selected = [core.WEB[k] for k, c in self.sources.items() if c.isChecked()]
        sites = t(" і ").join(selected)
        if selected:
            message = t(
                "Пошуковий запит отримають {sites}."
                if len(selected) > 1
                else "Пошуковий запит отримає {sites}.",
                sites=sites,
            )
        elif self.chats:
            message = t("Пошук лише в чатах. Слова перевіряються на цьому ПК.")
        else:
            message = t("Вибери сайт або чати Telegram.")
        self.destination.setText(message)
        self.choose.setText(f"Telegram · {len(self.chats)}" if self.chats else t("Telegram…"))
        self.clear_chats.setVisible(bool(self.chats))
        self.clear_chats.setAccessibleName(t("Прибрати Telegram з цього пошуку"))

    def reset_chats(self):
        self.chats = []
        self.chat_alerts = False
        self.update_chats()

    def pick(self):
        catalog = self.connect_reader(self) if self.connect_reader else None
        if catalog is None:
            return
        picker = Picker(self, catalog, self.chats, self.chat_alerts)
        if picker.exec():
            self.chats = sorted(picker.selection)
            self.chat_alerts = picker.send.isChecked() and bool(self.chats)
            self.update_chats()
        picker.deleteLater()

    def field(self, box, title, value, hint):
        field = QLineEdit(value)
        field.setFixedHeight(40)
        field.setAccessibleName(title)
        field.setPlaceholderText(hint)
        name = label(title, "section")
        name.setBuddy(field)
        box.addWidget(name)
        box.addWidget(field)
        error = label("", "warning")
        error.setFixedHeight(16)
        self.errors[field] = error
        box.addWidget(error)
        return field

    def minimum(self):
        value = 10 if self.sources["prom"].isChecked() else 3
        self.interval.set_minimum(value)

    def submit(self):
        for error in self.errors.values():
            error.clear()
        self.message.clear()
        for field, error in self.errors.items():
            if field is not self.terms and not field.text().strip():
                continue
            try:
                if field in (self.budget, self.minimum_price):
                    searches.budget(field.text())
                else:
                    words = searches.words(field.text())
                    if field is self.terms and len(words) > 6:
                        raise ValueError()
            except ValueError:
                if field in (self.require, self.exclude):
                    self.advanced.setChecked(True)
                    self.expand()
                error.setText(
                    t("Від 1 до 9 999 999 грн")
                    if field in (self.budget, self.minimum_price)
                    else t("Введи до шести назв через кому, по 2–48 символів.")
                    if field is self.terms
                    else t("До 12 фраз по 2–48 символів")
                )
                field.setFocus()
                return
        try:
            cfg = core.criteria(
                self.terms.text(),
                self.require.text(),
                self.exclude.text(),
                self.budget.text(),
                [key for key, check in self.sources.items() if check.isChecked()],
                self.interval.value(),
                self.chats,
                self.chat_alerts,
                minimum_price=self.minimum_price.text(),
                strict_budget=self.strict.isChecked(),
            )
        except ValueError as error:
            self.message.setText(str(error))
            self.sources["olx"].setFocus()
            return
        self.saved.emit(cfg)


class SearchDialog(QDialog):
    def __init__(self, parent, cfg=None, *, copying=False):
        super().__init__(parent)
        self.setWindowTitle("tiltPing")
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        self.form = SearchForm(cfg, self.reject, parent.connect_reader, copying=copying)
        self.form.saved.connect(self.save)
        box.addWidget(self.form)
        self.resize(550, 650)
        screen = self.screen()
        if screen:
            self.setMaximumHeight(max(320, screen.availableGeometry().height() - 54))

    def save(self, cfg):
        self.cfg = cfg
        self.accept()


class PairDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Особисті сповіщення"))
        self.setFixedWidth(490)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 20)
        box.setSpacing(14)
        box.addWidget(label(t("Особисті сповіщення"), "heading"))
        box.addWidget(
            label(
                t(
                    "Бот надсилає нові збіги й зниження ціни на телефон. Вхід для пошуку в чатах не потрібен."
                ),
                "muted",
            )
        )
        box.addWidget(
            label(t("1. Створи окремого бота через /newbot у @BotFather. Встав його токен нижче."))
        )
        self.token = QLineEdit()
        self.token.setPlaceholderText(t("Токен BotFather"))
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setAccessibleName(t("Токен BotFather"))
        box.addWidget(self.token)
        box.addWidget(
            label(t("2. Надішли цей код у приватний чат зі своїм новим ботом протягом 5 хвилин."))
        )
        self.code = "tilt-" + secrets.token_hex(8)
        self.expires = monotonic() + 300
        code = QLineEdit(self.code)
        code.setReadOnly(True)
        code.setAccessibleName(t("Код підключення"))
        box.addLayout(line(code, button(t("Копіювати"), lambda: (code.selectAll(), code.copy()))))
        box.addWidget(
            label(
                t(
                    "3. Натисни «Підключити». Бот отримає назву пошуку, ціну, опис і посилання для збігів із сайтів. Для чатів сповіщення вмикаються окремо. Токен зберігаємо в пам’яті до виходу."
                ),
                "muted",
            )
        )
        self.message = label("", "warning")
        box.addWidget(self.message)
        self.submit_button = button(t("Підключити"), self.submit, "primary")
        box.addLayout(line(None, button(t("Скасувати"), self.reject), self.submit_button))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)

    def submit(self):
        if monotonic() > self.expires:
            self.message.setText(t("Код прострочено. Відкрий це вікно ще раз."))
            return
        self.token.setEnabled(False)
        self.submit_button.setEnabled(False)
        self.message.setText(t("Перевіряю код…"))
        self.future = background(network.pair, self.token.text().strip(), self.code)
        self.timer.start(200)

    def check(self):
        if not self.future.done():
            return
        self.timer.stop()
        if self.future.result() and monotonic() <= self.expires:
            self.account = self.token.text().strip(), self.future.result()
            self.accept()
        else:
            self.message.setText(
                t(
                    "Не знайдено код. Перевір токен, приватний чат і з’єднання. Потрібен окремий бот без вебхука."
                )
            )
            self.token.setEnabled(True)
            self.submit_button.setEnabled(True)
