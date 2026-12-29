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

    def drawPrimitive(self, element, option, painter, widget=None):
        if (
            element in (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorItemViewItemCheck)
            and option.state & QStyle.State_On
        ):
            from PySide6.QtGui import QColor

            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#2765ae"))
            painter.drawRoundedRect(option.rect, 3, 3)
            self.check.paint(painter, option.rect)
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


def stylesheet(dark):
    if dark:
        bg, panel, ink, muted = "#101113", "#191a1e", "#f3f3f4", "#b0b1b9"
        border, hover, accent, focus, warning = "#37383e", "#292b30", "#ffb188", "#8fc9ff", "#ff9c94"
    else:
        bg, panel, ink, muted = "#ffffff", "#f5f5f7", "#19191b", "#606067"
        border, hover, accent, focus, warning = "#dedee2", "#e7e7eb", "#a74321", "#166bcd", "#b83224"
    return f"""
    QWidget {{color:{ink}; font-size:14px; selection-background-color:{hover}; selection-color:{ink};}}
    QWidget#main, QDialog, QTableWidget, QHeaderView::section, QTableCornerButton::section {{background:{bg}; border:0;}}
    QFrame#sidebar, QListWidget {{background:{panel}; border:0;}}
    QFrame#sidebar {{border-right:1px solid {border};}}
    QLabel#brand {{font-size:24px; font-weight:800; letter-spacing:-0.4px;}}
    QLabel#heading {{font-size:25px; font-weight:700; letter-spacing:-0.6px;}}
    QLabel#muted {{font-size:13px; color:{muted};}}
    QLabel#warning {{color:{warning}; font-size:13px;}}
    QPushButton,QLineEdit,QSpinBox,QComboBox {{background:{bg}; border:1px solid {border}; border-radius:7px; padding:8px;}}
    QPushButton {{font-weight:600; padding:8px 14px;}}
    QPushButton#action {{background:transparent; padding:0; border-color:transparent; color:{ink};}}
    QPushButton:hover, QPushButton#action:hover {{background:{hover};}}
    QPushButton#primary {{background:{ink}; color:{bg}; border-color:{ink};}}
    QPushButton#primary:hover {{background:{accent};}}
    QPushButton#primary:disabled, QPushButton:disabled {{background:{panel}; color:{muted}; border-color:{border};}}
    QPushButton:focus, QPushButton#primary:focus, QPushButton#action:focus, QLineEdit:focus, QSpinBox:focus,
    QComboBox:focus,QCheckBox:focus, QTabBar::tab:focus {{border:1px solid {focus};}}
    QListWidget::item {{padding:12px 9px; border-radius:6px; margin-bottom:3px;}}
    QListWidget::item:selected {{background:{hover}; color:{ink};}}
    QListWidget::item:hover:!selected {{background:{bg};}}
    QTableWidget::item {{padding:4px; border-bottom:1px solid {border};}}
    QTableWidget::item:selected {{background:{hover};}}
    QHeaderView::section {{padding:9px 6px; border-bottom:1px solid {border}; font-size:12px; color:{muted};}}
    QTabBar::tab {{padding:9px 10px; color:{muted}; border-bottom:2px solid transparent;}}
    QTabBar::tab:selected {{color:{ink}; border-bottom-color:{accent}; font-weight:600;}}
    QComboBox QAbstractItemView {{color:{ink};background:{panel};selection-background-color:{hover};selection-color:{ink};}}
    QComboBox::drop-down {{width:22px; border:0;}}
    QComboBox::down-arrow {{image:none;}}
    QCheckBox::indicator:unchecked, QListWidget::indicator:unchecked {{width:15px; height:15px; border:1px solid {muted}; border-radius:3px; background:{bg};}}
    QLineEdit,QSpinBox {{placeholder-text-color:{muted};}}
    QScrollBar:vertical {{background:{bg}; width:10px; border:0; margin:0;}}
    QScrollBar::handle:vertical {{background:{border}; min-height:32px; border-radius:4px;}}
    QScrollBar::handle:vertical:hover {{background:{muted};}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0;}}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background:none;}}
    QToolTip {{background:{ink}; color:{bg}; padding:5px; border:none;}}
    """
