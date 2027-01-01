import secrets
from time import monotonic

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QGridLayout,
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
from desktop.keywords import Keywords
from desktop.runner import background
from desktop.ui import button, label, line, show_hint


class Upcoming(QCheckBox):
    def enterEvent(self, event):
        super().enterEvent(event)
        show_hint(self, self.toolTip())

    def event(self, event):
        return True if event.type() == QEvent.ToolTip else super().event(event)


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
        self.scroll = scroll = QScrollArea()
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
        self.tip += "\n\n" + t("Приклад для iPhone 17 Pro на 256 ГБ")
        self.tip += "\n" + t("Назви — iPhone 17 Pro, Айфон 17 Про")
        self.tip += "\n" + t(
            "Додатково — 256. Слово «новий» у цьому списку пропустить і новий телефон з іншою пам’яттю."
        )
        self.tip += "\n" + t(
            "Виключити — Pro Max, Про Макс, чохол для, скло для, кабель для, шнур для, зарядка для, на запчастини, case for."
        )
        self.tip += "\n\n" + t(
            "Окреме слово «чохол» відсіє й телефон із чохлом у комплекті. Якщо пам’ять неважлива, залиш додаткові слова порожніми."
        )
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
        self.alias = QLineEdit()
        self.alias.setAccessibleName(t("Назва пошуку"))
        self.alias.setMaxLength(64)
        self.alias.setPlaceholderText(t("Якщо залишити порожнім, використаємо першу фразу"))
        if cfg and cfg["name"] not in (cfg["any"][0], ", ".join(cfg["any"])):
            self.alias.setText(cfg["name"])
        self.terms = self.field(
            box, t("Назва товару"), ", ".join(cfg.get("any", [])), t("iPhone 17 Pro, Айфон 17 Про")
        )
        box.addWidget(
            label(
                t("Enter або кома додає фразу. На сайти надсилаємо до двох перших різних запитів."),
                "muted",
            )
        )
        box.addSpacing(5)
        box.addWidget(label(t("Назва пошуку"), "section"))
        box.addWidget(self.alias)
        box.addSpacing(6)
        price_row = QGridLayout()
        price_row.setHorizontalSpacing(10)
        price_row.setVerticalSpacing(5)
        box.addLayout(price_row)
        for i, title in enumerate((t("Від, грн"), t("До, грн"), t("Інтервал перевірок"))):
            price_row.addWidget(label(title, "section"), 0, i)
            price_row.setColumnStretch(i, 2 if i == 2 else 1)
        for i, (key, title) in enumerate(
            (("minimum_uah", t("Від, грн")), ("budget_uah", t("До, грн")))
        ):
            field = QLineEdit(str(cfg.get(key) or ""))
            field.setPlaceholderText(t("Від") if not i else t("До"))
            field.setAccessibleName(title)
            field.setFixedHeight(40)
            price_row.addWidget(field, 1, i)
            self.errors[field] = label("", "warning")
            self.errors[field].hide()
            price_row.addWidget(self.errors[field], 2, i)
        self.minimum_price, self.budget = list(self.errors)[1:]
        self.interval = IntervalBox(cfg.get("minutes", 15))
        self.interval.setFixedHeight(40)
        self.interval.setAccessibleName(t("Інтервал перевірок"))
        price_row.addWidget(self.interval, 1, 2)
        self.strict = QCheckBox(t("Показувати лише в бюджеті"))
        self.strict.setChecked(bool(cfg.get("strict_budget")))
        self.strict.setToolTip(
            t("Приховує ціни поза межами й невідомі ціни. Сповіщення налаштовуються окремо.")
        )
        box.addWidget(self.strict)
        self.terms.setToolTip(self.tip)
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
            left,
            t("Додаткові слова"),
            ", ".join(cfg.get("require", [])),
            t("256 · для 256 ГБ або 256 GB"),
        )
        self.exclude = self.field(
            right,
            t("Виключити"),
            ", ".join(cfg.get("exclude", [])),
            t("Pro Max, чохол для, скло для"),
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
        self.rozetka = Upcoming("Rozetka")
        self.rozetka.setEnabled(False)
        self.rozetka.setToolTip(t("Незабаром"))
        self.rozetka.setAccessibleDescription(self.rozetka.toolTip())
        box.addLayout(
            line(*self.sources.values(), self.rozetka, self.choose, self.clear_chats, None)
        )
        box.addWidget(self.destination)
        box.addLayout(line(self.advanced, None))
        box.addWidget(self.filters)
        self.notify = {}
        self.alert_box = QWidget()
        options = QVBoxLayout(self.alert_box)
        options.setContentsMargins(0, 0, 0, 0)
        for key, title in (
            ("new", t("Нові оголошення")),
            ("drop", t("Зниження ціни")),
            ("enter", t("Входження в бюджет")),
            ("within", t("Сповіщати лише в бюджеті")),
        ):
            check = QCheckBox(title)
            check.setChecked(core.notification_rules(cfg)[key])
            self.notify[key] = check
            check.toggled.connect(self.sync_alerts)
        options.addLayout(line(self.notify["new"], self.notify["drop"], None))
        options.addLayout(line(self.notify["enter"], self.notify["within"], None))
        self.alert_box.hide()
        self.alert_button = button("", self.sync_alerts, "flat")
        self.alert_button.setCheckable(True)
        for field in (self.budget, self.minimum_price):
            field.textChanged.connect(self.sync_alerts)
        self.sync_alerts()
        box.addLayout(line(self.alert_button, None))
        box.addWidget(self.alert_box)
        self.advanced.clicked.connect(self.scroll_options)
        self.alert_button.clicked.connect(self.scroll_options)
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
            field.textEdited.connect(lambda _, f=field: self.field_error(f, ""))
        self.setTabOrder(self.interval, self.strict)
        self.setTabOrder(self.strict, self.sources["olx"])
        self.setTabOrder(self.clear_chats, self.advanced)
        self.setTabOrder(self.advanced, self.require)
        self.setTabOrder(self.require, self.exclude)

    def scroll_options(self):
        target = self.alert_box if self.alert_button.isChecked() else self.filters
        if not target.isHidden():
            QTimer.singleShot(0, target, lambda: self.scroll.ensureWidgetVisible(target))

    def sync_alerts(self):
        budget = bool(self.budget.text().strip() or self.minimum_price.text().strip())
        self.strict.setEnabled(budget)
        self.notify["within"].setEnabled(budget)
        self.notify["enter"].setEnabled(budget)
        show = self.alert_button.isChecked()
        self.alert_box.setVisible(show)
        selected = [
            c.text()
            for k, c in self.notify.items()
            if k != "within" and c.isChecked() and c.isEnabled()
        ]
        self.alert_button.setText(
            ("−   " if show else "+   ")
            + t("Сповіщення")
            + " · "
            + (str(len(selected)) if selected else t("Вимкнено"))
        )
        self.alert_button.setToolTip(", ".join(selected))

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
            self.alias.text(),
            [c.isChecked() for c in self.notify.values()],
        )

    def restore(self, draft):
        fields, minutes, sites, self.chats, self.chat_alerts, expanded, strict, name, rules = draft
        self.alias.setText(name)
        for c, value in zip(self.notify.values(), rules):
            c.setChecked(value)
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
        field = Keywords(6 if not self.errors else 12)
        field.setText(value)
        field.setFixedHeight(40)
        field.setAccessibleName(title)
        field.example = hint
        field.setPlaceholderText(hint)
        name = label(title, "section")
        name.setBuddy(field)
        box.addWidget(name)
        box.addWidget(field)
        box.addWidget(field.chips)
        error = label("", "warning")
        error.hide()
        error.setWordWrap(True)
        self.errors[field] = error
        field.invalid.connect(lambda msg: self.field_error(field, msg))
        if value:
            field.commit()
        box.addWidget(error)
        return field

    def field_error(self, field, msg):
        error = self.errors.get(field)
        if error is not None:
            error.setText(msg)
            error.setVisible(bool(msg))

    def minimum(self):
        value = 10 if self.sources["prom"].isChecked() else 3
        self.interval.set_minimum(value)

    def submit(self):
        for error in self.errors.values():
            error.clear()
            error.hide()
        self.message.clear()
        for field, error in self.errors.items():
            if field is not self.terms and not field.text().strip():
                continue
            if isinstance(field, Keywords) and not field.commit():
                field.setFocus()
                return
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
                error.show()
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
        if self.alias.text().strip():
            cfg["name"] = self.alias.text().strip()
        cfg["notify"] = {
            key: check.isEnabled() and check.isChecked() for key, check in self.notify.items()
        }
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
        self.initial = self.form.draft()
        self.resize(580, 710)
        screen = self.screen()
        if screen:
            self.setMaximumHeight(max(320, screen.availableGeometry().height() - 54))

    def reject(self):
        if self.initial != self.form.draft():
            from desktop.window import confirm

            if not confirm(
                self, t("Відхилити зміни?"), t("Незбережені умови пошуку буде втрачено.")
            ):
                return
        super().reject()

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
        if self.timer.isActive():
            return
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
