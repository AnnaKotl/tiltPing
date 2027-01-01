"""A replayable introduction. All three instructions stay visible without motion."""

from PySide6.QtCore import QEasingCurve, QPointF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QVBoxLayout, QStyle

from desktop.i18n import t
from desktop.ui import accent, button, label, line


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
        groups = QVBoxLayout()
        groups.setSpacing(19)
        box.addLayout(groups)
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
                    t("Додавай оголошення в обране, стеж за цінами й приховуй зайве."),
                    t("42 000 → 39 000 грн  ·  −3 000 грн"),
                ),
            ]
        ):
            group = QVBoxLayout()
            group.setSpacing(4)
            step = button(f"{i + 1}.  {title}", lambda _, n=i: self.choose(n), "introStep")
            step.setCheckable(True)
            sample = t("Приклад · {example}", example=example)
            step.setAccessibleDescription(f"{hint} {sample}")
            self.steps.append(step)
            group.addWidget(step)
            for text, role in ((hint, "muted"), (sample, "introExample")):
                detail = label(text, role)
                detail.setIndent(31)
                group.addWidget(detail)
            groups.addLayout(group)
        box.addSpacing(5)
        self.pause = button(t("Призупинити"), self.toggle, "flat")
        skip = button(t("Пропустити"), self.reject)
        start = button(t("До пошуку"), self.accept, "primary")
        box.addLayout(line(self.pause, None, skip, start))
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(520)
        self.motion.setEasingCurve(QEasingCurve.InOutCubic)
        self.motion.valueChanged.connect(self.move_marker)
        self.timer = QTimer(self)
        self.timer.setInterval(4500)
        self.timer.timeout.connect(lambda: self.step(self.index + 1))
        self.step(0)
        if self.style().styleHint(QStyle.SH_Widget_Animate):
            self.timer.start()
        else:
            self.pause.hide()
        start.setFocus()
        self.ensurePolished()
        self.resize(self.width(), box.totalHeightForWidth(self.width()))

    def step(self, n):
        self.motion.stop()
        self.index = n % len(self.steps)
        for i, btn in enumerate(self.steps):
            btn.setChecked(self.index == i)
        if self.timer.isActive() and self.index:
            self.motion.setStartValue(float(self.index - 1))
            self.motion.setEndValue(float(self.index))
            self.motion.start()
        else:
            self.move_marker(self.index)

    def move_marker(self, position):
        self.position = position
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        # Anchor the track to actual title positions, including wrapped translations.
        points = [QPointF(b.x() + 10.5, b.geometry().center().y() + 0.5) for b in self.steps]
        i = int(self.position)
        end = points[min(i + 1, len(points) - 1)]
        marker = points[i] + (end - points[i]) * (self.position - i)
        active = QColor(accent(self.palette().text().color().lightness() > 128))
        muted = self.steps[0].palette().buttonText().color()
        muted.setAlpha(105)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(muted, 1))
            painter.drawLine(points[0], points[-1])
            painter.setPen(QPen(active, 1))
            painter.drawLine(points[0], marker)
            for n, center in enumerate(points):
                painter.setPen(QPen(active if n <= self.position else muted, 1.5))
                painter.setBrush(active if n <= self.position else self.palette().window().color())
                painter.drawEllipse(center, 3, 3)
            halo = QColor(active)
            halo.setAlpha(42)
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(marker, 9, 9)
            painter.setBrush(active)
            painter.drawEllipse(marker, 4, 4)

    def choose(self, n):
        if self.timer.isActive():
            self.toggle()
        self.step(n)

    def toggle(self):
        if self.timer.isActive():
            self.timer.stop()
            self.motion.stop()
            self.move_marker(self.index)
            self.pause.setText(t("Продовжити"))
        else:
            self.timer.start()
            self.pause.setText(t("Призупинити"))
