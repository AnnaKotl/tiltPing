"""Select result categories without closing the menu after each choice."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QMenu, QPushButton

from desktop import marks
from desktop.i18n import t
from desktop.ui import paint_chevron


class CategoryMenu(QMenu):
    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and action and action.isCheckable():
            action.trigger()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if (
            event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)
            and action
            and action.isCheckable()
        ):
            action.trigger()
            return
        super().keyPressEvent(event)


class CategoryFilter(QPushButton):
    categories_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("categoryFilter")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(t("Фільтр оголошень"))
        self.menu_widget = CategoryMenu(self)
        self.menu_widget.setObjectName("categories")
        self.setMenu(self.menu_widget)
        self.categories = ()
        self.options = {}
        labels = (
            t("Основні"),
            t("Усі"),
            t("Непереглянуті"),
            t("Відстежую"),
            t("Обране"),
            t("Є контакт"),
            t("Не цікаво"),
            t("Закриті"),
            t("Без сповіщень"),
            t("Можливі повтори"),
            t("Зниження"),
            t("Зростання"),
        )
        for key, title in zip(marks.FILTERS, labels, strict=True):
            action = self.menu_widget.addAction(title)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, category=key: self.choose(category, checked))
            self.options[key] = action
            if key == "all":
                self.menu_widget.addSeparator()
        self.set_categories(("active",))

    def sizeHint(self):
        size = super().sizeHint()
        # Reserve equal space on both sides so the caption stays centered.
        metrics = self.fontMetrics()
        widest = max(metrics.horizontalAdvance(a.text()) for a in self.options.values())
        size.setWidth(max(150, widest + 52))
        return size

    def paintEvent(self, event):
        super().paintEvent(event)
        paint_chevron(self)

    def choose(self, category, checked):
        if category in ("active", "all"):
            self.set_categories((category,))
            return
        selected = set(self.categories) - {"active", "all"}
        if checked:
            selected.add(category)
        else:
            selected.discard(category)
        self.set_categories(selected)

    def set_categories(self, categories):
        categories = tuple(key for key in marks.FILTERS if key in categories) or ("active",)
        for key, action in self.options.items():
            action.setChecked(key in categories)
        titles = [self.options[key].text() for key in categories]
        summary = titles[0] if len(titles) == 1 else t("Категорії · {n}", n=len(titles))
        self.setText(summary)
        self.setAccessibleDescription(", ".join(titles))
        self.setToolTip(", ".join(titles))
        if categories != self.categories:
            self.categories = categories
            self.categories_changed.emit()
