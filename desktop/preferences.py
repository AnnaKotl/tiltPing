"""Desktop preferences and short, offline help."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout

from desktop import i18n
from desktop.chat_dialogs import FolderBox
from desktop.i18n import t
from desktop.ui import button, label, line

REPO = "https://github.com/AnnaKotl/tiltPing"
LINKEDIN = "https://www.linkedin.com/in/ankotliar/"


class Settings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Налаштування"))
        self.setFixedWidth(390)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(14)
        box.addWidget(label(t("Налаштування"), "heading"))
        self.language = FolderBox()
        self.language.setAccessibleName(t("Мова"))
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(i18n.language))
        self.theme = FolderBox()
        self.theme.setAccessibleName(t("Тема"))
        self.theme.addItems([t("Світла"), t("Темна")])
        self.theme.setCurrentIndex(int(parent.dark))
        for control in (self.language, self.theme):
            control.setMinimumWidth(175)
            box.addLayout(line(label(control.accessibleName(), "section"), None, control))
        box.addWidget(
            label(
                t("Мова застосунку й нових сповіщень. Тексти продавців залишаються в оригіналі."),
                "muted",
            )
        )
        box.addLayout(
            line(
                None,
                button(t("Скасувати"), self.reject),
                button(t("Застосувати"), self.accept, "primary"),
            )
        )


class Guide(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Довідка"))
        self.setFixedWidth(540)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(10)
        box.addWidget(label(t("Як працює tiltPing"), "heading"))
        for heading, details in [
            (
                t("Перевірки"),
                t("Кнопка ↻ перевіряє вибраний пошук один раз. Пауза зберігається.")
                + " "
                + t(
                    "Згорни вікно й залиш комп’ютер увімкненим. Під час сну й після виходу пошук зупиняється. Перевіряємо першу сторінку кожного запиту та до 100 останніх дописів у вибраному чаті."
                ),
            ),
            (
                t("Ціни та сповіщення"),
                t(
                    "Перший збір тихий. Далі сповіщаємо про нові збіги та зниження. Стрілки показують останню зміну ціни. Для сповіщень із чатів підключи бота тим самим акаунтом і дай дозвіл у виборі чатів."
                ),
            ),
            (
                t("Позначки"),
                t(
                    "Око закріплює оголошення вгорі. Мінус і хрест вимикають сповіщення про нього. Перекреслений дзвінок вимикає їх для всіх однакових назв на сайті або в чаті в цьому пошуку. Натисни ще раз, щоб скасувати."
                ),
            ),
            (
                t("Приватність"),
                t(
                    "Збіги й позначки Telegram зникають після виходу з акаунта. CSV містить лише оголошення із сайтів за поточним фільтром."
                ),
            ),
        ]:
            box.addWidget(label(heading, "section"))
            box.addWidget(label(details, "muted"))
        box.addLayout(
            line(
                button("GitHub ↗", lambda: QDesktopServices.openUrl(QUrl(REPO)), "flat"),
                button("LinkedIn ↗", lambda: QDesktopServices.openUrl(QUrl(LINKEDIN)), "flat"),
                None,
                button(t("Закрити"), self.accept, "primary"),
            )
        )


def share():
    QApplication.clipboard().setText(REPO)
