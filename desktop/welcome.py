"""A replayable introduction. All three instructions stay visible without motion."""

from PySide6.QtCore import QTimer, QPropertyAnimation
from PySide6.QtWidgets import QDialog, QVBoxLayout, QStyle, QGraphicsOpacityEffect

from desktop.i18n import t
from desktop.ui import label, line, button


class Welcome(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("tiltPing Desktop · BETA")
        self.setFixedWidth(515)
        box = QVBoxLayout(self)
        box.setContentsMargins(27, 25, 27, 25)
        box.setSpacing(12)
        box.addLayout(line(label("tiltPing", "brand"), label("BETA", "beta"), None))
        box.addWidget(label(t("Як стежити за цінами"), "heading"))
        self.steps = []
        for i, (title, hint, example) in enumerate(
            [
                (
                    t("Введи назву товару"),
                    t("Вибери сайти. За бажанням задай бюджет і підключи Telegram."),
                    t("iPhone 17 Pro  ·  до 40 000 грн"),
                ),
                (
                    t("Вибери частоту перевірок"),
                    t(
                        "Перша перевірка — без сповіщень. Залиш tiltPing запущеним.\n"
                        "Комп’ютер має бути онлайн і не переходити в режим сну.\n"
                        "Автономний пошук плануємо в наступних версіях."
                    ),
                    t("OLX + Prom  ·  кожні 30 хв"),
                ),
                (
                    t("Керуй оголошеннями"),
                    t(
                        "Додавай цікаві оголошення в обране, стеж за цінами й приховуй зайве."
                    ),
                    t("42 000 → 39 000 грн  ·  −3 000 грн"),
                ),
            ]
        ):
            step = button(f"{i + 1}    {title}", lambda _, n=i: self.choose(n), "flat")
            step.setCheckable(True)
            self.steps.append((step, example))
            box.addLayout(line(step, None))
            box.addWidget(label(hint, "muted"))
        self.example = label("", "summary")
        box.addWidget(self.example)
        self.pause = button(t("Призупинити"), self.toggle, "flat")
        box.addLayout(
            line(
                self.pause,
                None,
                button(t("Пропустити"), self.reject),
                button(t("До пошуку"), self.accept, "primary"),
            )
        )
        effect = QGraphicsOpacityEffect(self.example)
        effect.setOpacity(1)
        self.example.setGraphicsEffect(effect)
        self.fade = QPropertyAnimation(effect, b"opacity", self)
        self.fade.setStartValue(0.45)
        self.fade.setEndValue(1.0)
        self.fade.setDuration(240)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.step(self.index + 1))
        self.step(0)
        if self.style().styleHint(QStyle.SH_Widget_Animate):
            self.timer.start(3400)
        else:
            self.pause.hide()
        self.ensurePolished()
        self.resize(self.width(), box.totalHeightForWidth(self.width()))

    def step(self, n):
        self.index = n % len(self.steps)
        for i, (btn, _) in enumerate(self.steps):
            btn.setChecked(self.index == i)
        self.example.setText(self.steps[self.index][1])
        if self.timer.isActive():
            self.fade.start()

    def choose(self, n):
        if self.timer.isActive():
            self.toggle()
        self.step(n)

    def toggle(self):
        if self.timer.isActive():
            self.timer.stop()
            self.pause.setText(t("Продовжити"))
        else:
            self.timer.start(3400)
            self.pause.setText(t("Призупинити"))
