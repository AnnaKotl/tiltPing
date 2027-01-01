"""Desktop preferences and short, offline help."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QTabWidget, QVBoxLayout, QWidget

from desktop import i18n
from desktop.chat_dialogs import FolderBox
from desktop.i18n import t
from desktop.ui import button, label, line

REPO = "https://github.com/AnnaKotl/tiltPing"
LINKEDIN = "https://www.linkedin.com/in/ankotliar/"
ISSUES = REPO + "/issues/new/choose"
PRIVACY = REPO + "/blob/main/SETUP.md#desktop-privacy"


class Settings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Налаштування"))
        self.setMinimumWidth(480)
        self.reset_done = False
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(14)
        box.addWidget(label(t("Налаштування"), "heading"))
        tabs = QTabWidget()
        box.addWidget(tabs)
        appearance, data = QWidget(), QWidget()
        appearance.setObjectName("settingsPage")
        data.setObjectName("settingsPage")
        tabs.addTab(appearance, t("Вигляд"))
        tabs.addTab(data, t("Локальні дані"))
        layout = QVBoxLayout(appearance)
        layout.setSpacing(12)
        self.language = FolderBox()
        self.language.setAccessibleName(t("Мова"))
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(i18n.language))
        self.theme = FolderBox()
        self.theme.setAccessibleName(t("Тема"))
        for code, title in [
            ("system", t("Як у системі")),
            ("light", t("Світла")),
            ("dark", t("Темна")),
        ]:
            self.theme.addItem(title, code)
        self.theme.setCurrentIndex(self.theme.findData(parent.theme_mode))
        for control in (self.language, self.theme):
            control.setMinimumWidth(175)
            layout.addLayout(line(label(control.accessibleName(), "section"), None, control))
        layout.addWidget(
            label(
                t("Мова застосунку й нових сповіщень. Тексти продавців залишаються в оригіналі."),
                "muted",
            )
        )
        layout.addStretch()
        storage = QVBoxLayout(data)
        storage.setSpacing(9)
        storage.addWidget(label(t("Очистити зібрані результати"), "section"))
        storage.addWidget(
            label(
                t(
                    "Прибирає поточну видачу. Пошуки, історія змін і позначки залишаються. Наступний збір буде тихим."
                ),
                "muted",
            )
        )
        storage.addLayout(
            line(button(t("Очистити результати"), lambda: parent.clear_local(False)), None)
        )
        storage.addWidget(label(t("Скинути застосунок"), "section"))
        storage.addWidget(
            label(
                t(
                    "Видаляє пошуки, історію, позначки та налаштування цього Desktop. Від’єднує Telegram і бота. CSV та резервні копії залишаються."
                ),
                "muted",
            )
        )
        storage.addLayout(line(button(t("Видалити локальні дані"), self.reset, "danger"), None))
        storage.addStretch()
        box.addLayout(
            line(
                None,
                button(t("Закрити"), self.reject),
                button(t("Застосувати"), self.accept, "primary"),
            )
        )

    def reset(self):
        if self.parent().clear_local(True):
            self.reset_done = True
            self.accept()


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
        box.addWidget(
            label(
                t(
                    "Ціни й доступність можуть змінитися. Перевір оголошення в джерелі перед покупкою. tiltPing не перевіряє продавців і не проводить платежі."
                ),
                "muted",
            )
        )
        box.addLayout(
            line(
                button(t("Приватність ↗"), lambda: QDesktopServices.openUrl(QUrl(PRIVACY)), "flat"),
                button(t("Знайомство"),parent.welcome,"flat"),
                button("LinkedIn ↗", lambda: QDesktopServices.openUrl(QUrl(LINKEDIN)), "flat"),
                None,
            )
        )
        box.addLayout(
            line(
                button("GitHub ↗", lambda: QDesktopServices.openUrl(QUrl(REPO)), "flat"),
                button(
                    t("Повідомити про проблему ↗"),
                    lambda: QDesktopServices.openUrl(QUrl(ISSUES)),
                    "flat",
                ),
                None,
                button(t("Закрити"), self.accept, "primary"),
            )
        )


def share():
    QApplication.clipboard().setText(REPO)
