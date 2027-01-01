"""Editable phrases, committed with Enter, comma or paste."""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QGridLayout, QLineEdit, QWidget
import searches
from desktop.i18n import t
from desktop.ui import button, show_hint


class Keywords(QLineEdit):
    invalid = Signal(str)

    def __init__(self, maximum):
        super().__init__()
        self.maximum = maximum
        self.tokens = []
        self.chips = QWidget()
        self.columns = 2 if maximum == 6 else 1
        self.grid = QGridLayout(self.chips)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        self.textEdited.connect(self.split_input)
        self.rebuild()

    def rebuild(self):
        while self.grid.count():
            old = self.grid.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.chips.setVisible(bool(self.tokens))
        if hasattr(self, "example"):
            self.setPlaceholderText(t("Додати фразу") if self.tokens else self.example)
        for i, value in enumerate(self.tokens):
            caption = self.fontMetrics().elidedText(value, Qt.ElideRight, 150)
            tag = button(caption + "  ×", lambda _, n=i: self.remove(n), "tag")
            tag.setToolTip(value)
            tag.setAccessibleName(t("Прибрати {term}", term=value))
            self.grid.addWidget(tag, i // self.columns, i % self.columns, Qt.AlignLeft)
        self.grid.setColumnStretch(self.columns, 1)

    def remove(self, n):
        del self.tokens[n]
        self.rebuild()
        self.setFocus()

    def text(self):
        return ", ".join(self.tokens + ([super().text().strip()] if super().text().strip() else []))

    def setText(self, text):
        self.tokens = []
        super().setText(text)
        self.rebuild()

    def clear(self):
        self.setText("")

    def commit(self):
        parts = list(self.tokens)
        duplicate = False
        for term in re.split("[,;\\n]", super().text()):
            term = term.strip()
            if not term:
                continue
            try:
                searches.words(term)
            except ValueError:
                self.invalid.emit(t("Введи фразу з 2–48 символів без посилань."))
                return False
            if term.casefold() in {x.casefold() for x in parts}:
                duplicate = True
            else:
                parts.append(term)
        if len(parts) > self.maximum:
            self.invalid.emit(t("Забагато фраз. Максимум — {n}.", n=self.maximum))
            return False
        self.tokens = parts
        super().clear()
        self.rebuild()
        self.invalid.emit("")
        if duplicate:
            show_hint(self, t("Ця фраза вже є у списку."), duration=1800)
        return True

    def split_input(self, value):
        if "," in value:
            self.commit()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Paste):
            from PySide6.QtWidgets import QApplication

            text = QApplication.clipboard().text()
            if any(c in text for c in ",;\n"):
                self.insert(text.replace("\n", ",").replace(";", ","))
                return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and super().text().strip():
            self.commit()
            return
        if event.key() == Qt.Key_Backspace and not super().text() and self.tokens:
            self.remove(len(self.tokens) - 1)
            return
        super().keyPressEvent(event)
