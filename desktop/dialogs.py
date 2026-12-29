import secrets
from time import monotonic

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import searches
from desktop import core, network
from desktop.chat_dialogs import Picker
from desktop.runner import background
from desktop.ui import button, label, line


class SearchForm(QWidget):
    saved = Signal(dict)

    def __init__(self, cfg=None, cancel=None, connect_reader=None):
        super().__init__()
        self.setMinimumWidth(480)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        box.addWidget(label("Редагувати пошук" if cfg else "Новий пошук", "heading"))
        box.addSpacing(10)
        cfg = cfg or {}
        self.errors = {}
        self.terms = self.field(box, "Назва товару", ", ".join(cfg.get("any", [])), "Наприклад, TX16S")
        fields = QHBoxLayout()
        fields.setSpacing(18)
        box.addLayout(fields)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(5)
        right.setSpacing(5)
        fields.addLayout(left)
        fields.addLayout(right)
        self.require = self.field(
            left, "Додаткові слова", ", ".join(cfg.get("require", [])), "Будь-яке зі списку"
        )
        self.exclude = self.field(
            right, "Виключити", ", ".join(cfg.get("exclude", [])), "Чохол, ремкомплект"
        )
        self.budget = self.field(left, "Бюджет, грн", str(cfg.get("budget_uah") or ""), "Без обмежень")
        self.budget.setToolTip("Збіги в межах бюджету виділено. Інші ціни теж видно.")
        self.terms.setToolTip("Один або два варіанти назви через кому.")
        self.interval = QSpinBox()
        self.interval.setButtonSymbols(QSpinBox.NoButtons)
        self.interval.setRange(3, 10080)
        self.interval.setValue(cfg.get("minutes", 15))
        self.interval.setSuffix(" хв")
        self.interval.setAccessibleName("Інтервал перевірок у хвилинах")
        right.addWidget(label("Інтервал перевірок"))
        right.addWidget(self.interval)
        self.hint = label("", "muted")
        self.hint.setFixedHeight(20)
        right.addWidget(self.hint)
        self.sources = {key: QCheckBox(title) for key, title in core.WEB.items()}
        for key, check in self.sources.items():
            check.setChecked(key in cfg.get("sources", ["olx"]))
        self.sources["prom"].toggled.connect(self.minimum)
        self.minimum()
        self.connect_reader = connect_reader
        self.chats = cfg.get("chats", [])
        self.chat_alerts = cfg.get("chat_alerts", False)
        self.choose = button("Чати Telegram…", self.pick)
        self.clear_chats = button("Прибрати", self.reset_chats)
        self.destination = label("", "muted")
        for check in self.sources.values():
            check.toggled.connect(self.update_chats)
        self.update_chats()
        box.addLayout(line(*self.sources.values(), None, self.choose, self.clear_chats))
        box.addWidget(self.destination)
        self.message = label("", "warning")
        self.message.setFixedHeight(22)
        self.terms.setFocus()
        box.addWidget(self.message)
        ok = button("Зберегти" if cfg else "Почати пошук", self.submit, "primary")
        ok.setDefault(False)
        box.addLayout(line(None, button("Скасувати", cancel), ok) if cancel else line(ok))
        for field in self.errors:
            field.returnPressed.connect(self.submit)
            field.textEdited.connect(lambda _, f=field: self.errors[f].clear())
        self.setTabOrder(self.require, self.exclude)
        self.setTabOrder(self.exclude, self.budget)

    def update_chats(self):
        selected = [core.WEB[k] for k, c in self.sources.items() if c.isChecked()]
        sites = " і ".join(selected)
        if selected:
            verb = "отримають" if len(selected) > 1 else "отримає"
            message = f"Пошуковий запит {verb} {sites}."
        elif self.chats:
            message = "Пошук лише в чатах. Слова перевіряються на цьому ПК."
        else:
            message = "Вибери сайт або чати Telegram."
        self.destination.setText(message)
        self.choose.setText(f"Telegram · {len(self.chats)}" if self.chats else "Чати Telegram…")
        self.clear_chats.setVisible(bool(self.chats))
        self.clear_chats.setAccessibleName("Прибрати Telegram з цього пошуку")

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
        field.setAccessibleName(title)
        field.setPlaceholderText(hint)
        box.addWidget(label(title))
        box.addWidget(field)
        error = label("", "warning")
        error.setFixedHeight(20)
        self.errors[field] = error
        box.addWidget(error)
        return field

    def minimum(self):
        value = 10 if self.sources["prom"].isChecked() else 3
        self.interval.setMinimum(value)
        self.hint.setText(f"Від {value} хв до 7 діб")

    def submit(self):
        for error in self.errors.values():
            error.clear()
        self.message.clear()
        for field, error in self.errors.items():
            if field is not self.terms and not field.text().strip():
                continue
            try:
                if field is self.budget:
                    searches.budget(field.text())
                elif len(searches.words(field.text())) > 2 and field is self.terms:
                    raise ValueError()
            except ValueError:
                error.setText(
                    "Від 1 до 9 999 999 грн"
                    if field is self.budget
                    else "Введи одну або дві назви через кому, по 2–48 символів."
                    if field is self.terms
                    else "До 12 фраз по 2–48 символів"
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
            )
        except ValueError as error:
            self.message.setText(str(error))
            self.sources["olx"].setFocus()
            return
        self.saved.emit(cfg)


class SearchDialog(QDialog):
    def __init__(self, parent, cfg=None):
        super().__init__(parent)
        self.setWindowTitle("tiltPing")
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        self.form = SearchForm(cfg, self.reject, parent.connect_reader)
        self.form.saved.connect(self.save)
        box.addWidget(self.form)

    def save(self, cfg):
        self.cfg = cfg
        self.accept()


class PairDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Особисті сповіщення")
        self.setFixedWidth(490)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 20)
        box.setSpacing(14)
        box.addWidget(label("Telegram на час сеансу", "heading"))
        box.addWidget(
            label("1. Створи окремого бота через /newbot у @BotFather. Встав його токен нижче.")
        )
        self.token = QLineEdit()
        self.token.setPlaceholderText("Токен BotFather")
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setAccessibleName("Токен BotFather")
        box.addWidget(self.token)
        box.addWidget(
            label("2. Надішли цей код у приватний чат зі своїм новим ботом протягом 5 хвилин.")
        )
        self.code = "tilt-" + secrets.token_hex(8)
        self.expires = monotonic() + 300
        code = QLineEdit(self.code)
        code.setReadOnly(True)
        code.setAccessibleName("Код підключення")
        box.addLayout(line(code, button("Копіювати", lambda: (code.selectAll(), code.copy()))))
        box.addWidget(
            label(
                "3. Натисни «Підключити». Бот отримає назву пошуку, ціну, опис і посилання для збігів із сайтів. Для чатів сповіщення вмикаються окремо. Токен зберігаємо в пам’яті до виходу.",
                "muted",
            )
        )
        self.message = label("", "warning")
        box.addWidget(self.message)
        self.submit_button = button("Підключити", self.submit, "primary")
        box.addLayout(line(None, button("Скасувати", self.reject), self.submit_button))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)

    def submit(self):
        if monotonic() > self.expires:
            self.message.setText("Код прострочено. Відкрий це вікно ще раз.")
            return
        self.token.setEnabled(False)
        self.submit_button.setEnabled(False)
        self.message.setText("Перевіряю код…")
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
                "Не знайдено код. Перевір токен, приватний чат і з’єднання. Потрібен окремий бот без вебхука."
            )
            self.token.setEnabled(True)
            self.submit_button.setEnabled(True)
