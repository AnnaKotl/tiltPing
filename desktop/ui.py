"""Desktop controls shared by the search list and editor."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProxyStyle,
    QPushButton,
    QStyle,
    QToolTip,
)

PATHS = {
    "refresh": "M21 4v6h-6M3 20v-6h6M20 10a8.5 8.5 0 0 0-16-2M4 14a8.5 8.5 0 0 0 16 2",
    "watching": "M1.5 12Q12-4 22.5 12 12 28 1.5 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "favorite": "M12 2l3.1 6.5 7 1-5.1 5 1.2 7L12 18l-6.2 3.5 1.2-7-5.1-5 7-1Z",
    "contact": "M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6Q3 4 5 4ZM8 9h8M8 13h5",
    "ignored": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12h8",
    "closed": "M5 5l14 14M19 5 5 19",
    "muted": "M3 3l18 18M18 13V9a6 6 0 0 0-9-5M6 7v5l-3 5h14m-7 3a2 2 0 0 0 4 0",
    "pulse": "M2 13h5l3-9 4 16 3-10 2 3h3",
    "settings": "M3 7h4m6 0h8M3 17h9m6 0h3M13 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "export": "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    "share": "M8 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0M8 11l8-5M8 13l8 5",
    "chart": "M4 20V12M10 20V4M16 20V9M22 20V6",
    "up": "M6 15l6-6 6 6",
    "plane": "M2 11 22 3l-5 18-6-6 5-6-8 5z",
    "check": "M5 12l5 5L19 7",
    "down": "M6 9l6 6 6-6",
    "plus": "M5 12h14M12 5v14",
    "edit": "M4 16 16 4q1-1 2 0l2 2q1 1 0 2L8 20l-5 1zM14 6l4 4",
    "trash": "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    "pause": "M8 5v14M16 5v14",
    "play": "M6 4l13 8-13 8z",
    "moon": "M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14z",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4",
    "copy": "M9 8h11v13H9zM5 16H3V3h11v2",
    "link": "M9 5H4v15h15v-5M11 13 20 4M12 4h8v8",
    "info": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.3",
}


def icon(name, color):
    pixmap = QPixmap()
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pixmap.loadFromData(svg.encode(), "SVG")
    return QIcon(pixmap)


class DesktopStyle(QProxyStyle):
    def __init__(self):
        super().__init__("Fusion")
        self.check = icon("check", "#ffffff")
        self.alt = icon("check", "#091721")

    def drawPrimitive(self, element, option, painter, widget=None):
        if (
            element in (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorItemViewItemCheck)
            and option.state & QStyle.State_On
        ):
            from PySide6.QtGui import QColor

            painter.save()
            painter.setPen(Qt.NoPen)
            dark = option.palette.text().color().lightness() > 128
            painter.setBrush(QColor(accent(dark)))
            painter.drawRoundedRect(option.rect, 3, 3)
            (self.alt if dark else self.check).paint(painter, option.rect)
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)


class Action(QPushButton):
    def __init__(self, name, title, callback):
        super().__init__()
        self.setObjectName("action")
        self.setFixedSize(36, 36)
        self.setIconSize(QSize(19, 19))
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(callback)
        self.update_action(name, title)

    def update_action(self, name, title):
        self.name = name
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setIcon(icon(name, self.palette().buttonText().color().name()))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self.toolTip(), self)

    def focusOutEvent(self, event):
        QToolTip.hideText()
        super().focusOutEvent(event)


def label(text, role=""):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(True)
    widget.setText(text)
    return widget


def button(text, action, role=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    widget.clicked.connect(action)
    return widget


def line(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(6)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


def accent(dark):
    return "#51e5ed" if dark else "#103c82"


def stylesheet(dark):
    if dark:
        bg, panel, ink, muted = "#0c1117", "#121922", "#edf3f8", "#9aaabc"
        border, hover, selected, warning = "#283441", "#1d2935", "#17323e", "#ff938c"
        paper, primary, button_hover = "#101720", "#06212b", "#8df6fa"
    else:
        bg, panel, ink, muted = "#ffffff", "#f3f6fa", "#101e33", "#58687c"
        border, hover, selected, warning = "#dbe2ec", "#e9eef6", "#dce8fb", "#b02b35"
        paper, primary, button_hover = "#f9fbfd", "#ffffff", "#1a509f"
    focus = accent(dark)
    return f"""
    QWidget {{color:{ink}; font-size:14px; selection-background-color:{selected}; selection-color:{ink};}}
    QWidget#main, QDialog, QTableWidget, QHeaderView, QHeaderView::section, QTableCornerButton::section {{background:{bg}; border:0;}}
    QFrame#sidebar, QListWidget {{background:{panel}; border:0;}}
    QFrame#sidebar {{border-right:1px solid {border};}}
    QFrame#rule {{background:{border}; max-height:1px; min-height:1px;}}
    QLabel#brand {{font-size:23px; font-weight:750; letter-spacing:-0.7px;}}
    QLabel#heading {{font-size:26px; font-weight:700; letter-spacing:-0.65px;}}
    QLabel#muted {{font-size:12px; font-weight:400; color:{muted};}}
    QLabel#section {{font-size:13px; font-weight:600;}}
    QLabel#summary {{font-size:13px; font-weight:550; background:{panel}; padding:12px; border-radius:6px;}}
    QLabel#warning {{color:{warning}; font-size:12px;}}
    QPushButton,QLineEdit,QSpinBox,QComboBox {{background:{paper}; border:1px solid {border}; border-radius:7px; padding:9px;}}
    QPushButton {{font-size:13px; font-weight:550; padding:9px 13px;}}
    QPushButton#action, QPushButton#flat {{background:transparent; padding:0; border-color:transparent; color:{muted};}}
    QPushButton#flat {{color:{focus}; padding:5px 6px;}}
    QPushButton:hover, QPushButton#action:hover, QPushButton#flat:hover {{background:{hover}; color:{ink};}}
    QPushButton#action:checked, QPushButton#flat:checked {{background:{selected}; color:{focus};}}
    QPushButton#primary {{background:{focus}; color:{primary}; border-color:{focus}; font-weight:650;}}
    QPushButton#primary:hover {{background:{button_hover};}}
    QPushButton#primary:disabled, QPushButton:disabled {{background:{panel}; color:{muted}; border-color:{border};}}
    QPushButton:focus, QPushButton#action:focus, QPushButton#flat:focus, QLineEdit:focus, QSpinBox:focus,
    QComboBox:focus,QCheckBox:focus, QTabBar::tab:focus {{border:1px solid {focus};}}
    QPushButton#primary:focus {{border:2px solid {ink};padding:8px 12px;}}
    QListWidget::item {{padding:11px 9px; border-radius:6px; margin-bottom:3px;}}
    QListWidget::item:selected {{background:{selected}; color:{ink};}}
    QListWidget::item:hover:!selected {{background:{hover};}}
    QTableWidget::item {{padding:4px; border-bottom:1px solid {border};}}
    QTableWidget::item:selected {{background:{selected};}}
    QHeaderView::section {{padding:10px 6px; border-bottom:1px solid {border}; font-size:12px; color:{muted};}}
    QTabBar::tab {{padding:10px 12px; color:{muted}; border-bottom:2px solid transparent;}}
    QTabBar::tab:selected {{color:{ink}; border-bottom-color:{focus}; font-weight:600;}}
    QComboBox QAbstractItemView {{color:{ink};background:{panel};selection-background-color:{selected};selection-color:{ink};}}
    QComboBox::drop-down {{width:22px; border:0;}}
    QComboBox::down-arrow {{image:none;}}
    QCheckBox {{spacing:7px; border:1px solid transparent;}}
    QCheckBox::indicator:unchecked, QListWidget::indicator:unchecked {{width:15px; height:15px; border:1px solid {muted}; border-radius:3px; background:{bg};}}
    QLineEdit,QSpinBox {{placeholder-text-color:{muted};}}
    QScrollBar:vertical {{background:{bg}; width:10px; border:0; margin:0;}}
    QScrollBar::handle:vertical {{background:{border}; min-height:32px; border-radius:4px;}}
    QScrollBar::handle:vertical:hover {{background:{muted};}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0;}}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background:none;}}
    QToolTip {{background:{ink}; color:{bg}; padding:5px; border:none;}}
    """
