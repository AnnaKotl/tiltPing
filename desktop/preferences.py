"""Desktop preferences and short, offline help."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QTabWidget, QVBoxLayout, QWidget

from desktop import backup, i18n, updates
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
        self.setMinimumWidth(695)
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
        alerts, connections = QWidget(), QWidget()
        for page, title in [
            (appearance, t("Загальні")),
            (alerts, t("Сповіщення")),
            (connections, t("Підключення")),
            (data, t("Дані та приватність")),
        ]:
            page.setObjectName("settingsPage")
            tabs.addTab(page, title)

        def pref(key, default):
            return (
                parent.settings.value(key, default, type=type(default))
                if parent.settings
                else default
            )

        notify = QVBoxLayout(alerts)
        self.notifications = QCheckBox(t("Системні сповіщення"))
        self.notifications.setChecked(pref("notifications", True))
        self.previews = QCheckBox(t("Показувати назву й ціну оголошень із сайтів"))
        self.previews.setChecked(pref("previews", False))
        self.notifications.toggled.connect(self.previews.setEnabled)
        self.previews.setEnabled(self.notifications.isChecked())
        notify.addWidget(self.notifications)
        notify.addWidget(self.previews)
        notify.addWidget(
            label(
                t(
                    "Перевір дозволи системи. Сповіщення можуть бути видимі на заблокованому екрані. Події налаштовуються в кожному пошуку."
                ),
                "muted",
            )
        )
        if not parent.tray or not parent.tray.supportsMessages():
            notify.addWidget(
                label(t("Системні повідомлення недоступні. Переглядай вкладку «Зміни»."), "warning")
            )
        notify.addStretch()
        links = QVBoxLayout(connections)
        for title, desc, widget in [
            (
                t("Пошук у Telegram"),
                t("Вхід потрібен лише для пошуку у вибраних групах і каналах."),
                parent.login,
            ),
            (
                t("Сповіщення на телефон"),
                t("Окремий бот доставляє сповіщення до виходу із застосунку."),
                parent.tg,
            ),
        ]:
            links.addWidget(label(title, "section"))
            links.addWidget(label(desc, "muted"))
            links.addLayout(
                line(button(widget.text(), lambda _, w=widget: self.connect_service(w)), None)
            )
        links.addStretch()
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
        self.close_mode = FolderBox()
        self.close_mode.setAccessibleName(t("Закриття вікна"))
        for key, title in (
            ("ask", t("Запитувати")),
            ("hide", t("Згорнути")),
            ("quit", t("Завершити роботу")),
        ):
            self.close_mode.addItem(title, key)
        self.close_mode.setCurrentIndex(max(0, self.close_mode.findData(pref("onClose", "ask"))))
        self.close_mode.setEnabled(bool(parent.tray))
        for control in (self.language, self.theme, self.close_mode):
            control.setMinimumWidth(175)
            layout.addLayout(line(label(control.accessibleName(), "section"), None, control))
        layout.addWidget(
            label(
                t("Мова застосунку й нових сповіщень. Тексти продавців залишаються в оригіналі."),
                "muted",
            )
        )
        layout.addLayout(
            line(
                label("tiltPing · BETA · " + updates.installed(), "section"),
                None,
                button(t("Перевірити оновлення"), self.check_updates),
            )
        )
        layout.addWidget(
            label(
                t("Перевірка звернеться до GitHub. Завантаження та встановлення вручну."), "muted"
            )
        )
        layout.addStretch()
        storage = QVBoxLayout(data)
        storage.setSpacing(9)
        size = (
            parent.db.execute("PRAGMA page_count").fetchone()[0]
            * parent.db.execute("PRAGMA page_size").fetchone()[0]
        )
        storage.addWidget(
            label(t("Розмір бази · {size} МБ", size=f"{size / 1048576:.2f}"), "muted")
        )
        storage.addWidget(
            label(
                t(
                    "Файл JSON містить назви, запити й правила для сайтів. Без чатів, доступів, історії та позначок. Зберігай його приватно."
                ),
                "muted",
            )
        )
        storage.addLayout(
            line(
                button(t("Зберегти пошуки"), lambda: backup.save(parent)),
                button(t("Відновити пошуки"), lambda: backup.restore(parent)),
                None,
            )
        )
        storage.addWidget(
            label(
                t(
                    "Для цін у USD та EUR запитуємо курс НБУ за датою. Ціни й пошукові фрази не передаємо."
                ),
                "muted",
            )
        )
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

    def check_updates(self):
        dialog = updates.UpdateDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def connect_service(self, widget):
        self.reject()
        widget.click()

    def accept(self):
        settings = self.parent().settings
        if settings and not self.reset_done:
            settings.setValue("onClose", self.close_mode.currentData())
            settings.setValue("notifications", self.notifications.isChecked())
            settings.setValue("previews", self.previews.isChecked())
        super().accept()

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
                    "Перший збір тихий. Далі сповіщаємо про нові збіги та зниження. Зелена ↓ означає зниження ціни, червона ↑ — зростання. У дужках — відсоток зміни. Для сповіщень із чатів підключи бота тим самим акаунтом і дай дозвіл у виборі чатів."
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
                button(t("Знайомство"), parent.welcome, "flat"),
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
