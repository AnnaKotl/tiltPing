"""Desktop controls shared by the search list and editor."""

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProxyStyle,
    QPushButton,
    QStyle,
)

PATHS = {
    "panel": "M3 4h18v16H3zM10 4v16M16 9l-3 3 3 3",
    "expand": "M3 4h18v16H3zM10 4v16M14 9l3 3-3 3",
    "find": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "bell": "M6 9a6 6 0 1 1 12 0v4l3 4H3l3-4zM10 20a2 2 0 0 0 4 0",
    "history": "M3 10a9 9 0 1 1 1 7M3 4v6h6M12 7v6l4 2",
    "refresh": "M21 4v6h-6M3 20v-6h6M20 10a8.5 8.5 0 0 0-16-2M4 14a8.5 8.5 0 0 0 16 2",
    "filter": "M3 5h18l-7 8v5l-4 2v-7z",
    "duplicate": "M8 8h12v12H8zM16 4H4v12M11 14h6m-3-3v6",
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


def paint_chevron(widget):
    with QPainter(widget) as painter:
        icon("down", widget.palette().text().color().name()).paint(
            painter, widget.width() - 24, widget.height() // 2 - 8, 16, 16
        )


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


class Hint(QLabel):
    """A tooltip drawn inside the window that owns its anchor."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("desktopHint")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.owner = None
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(self.dismiss)
        window.installEventFilter(self)
        self.hide()

    def dismiss(self):
        self.hide()
        self.expiry.stop()
        if self.owner is not None and self.owner is not self.parentWidget():
            self.owner.removeEventFilter(self)
        self.owner = None

    def present(self, owner, text, area, duration):
        self.dismiss()
        self.setText(text)
        self.ensurePolished()
        window = self.parentWidget()
        bounds = window.rect().adjusted(6, 6, -6, -6)
        if area is not None:
            region = QRect(owner.mapTo(window, owner.rect().topLeft()), owner.size())
            bounds = bounds.intersected(region.adjusted(6, 6, -6, -6))
        else:
            area = owner.rect()
        anchor = QRect(owner.mapTo(window, area.topLeft()), area.size())
        width = min(self.sizeHint().width(), bounds.width(), 350)
        if width <= 0:
            return
        height = self.heightForWidth(width)
        below = anchor.bottom() + 7
        above = anchor.top() - height - 6
        if below + height - 1 <= bounds.bottom():
            y = below
        elif above >= bounds.top():
            y = above
        else:
            return
        x = min(max(anchor.center().x() - width // 2, bounds.left()), bounds.right() - width + 1)
        self.setGeometry(x, y, width, height)
        self.owner = owner
        if owner is not window:
            owner.installEventFilter(self)
        self.raise_()
        self.show()
        if duration:
            self.expiry.start(duration)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Hide, QEvent.Resize, QEvent.WindowDeactivate) or (
            watched is self.owner
            and event.type() in (QEvent.Leave, QEvent.FocusOut, QEvent.MouseButtonPress)
        ):
            self.dismiss()
        return False


def show_hint(owner, text, area=None, *, duration=0):
    if not text or not owner.isVisible():
        return
    window = owner.window()
    hint = window.findChild(Hint, options=Qt.FindDirectChildrenOnly) or Hint(window)
    hint.present(owner, text, area, duration)


def hide_hint(owner):
    hint = owner.window().findChild(Hint, options=Qt.FindDirectChildrenOnly)
    if hint is not None and hint.owner is owner:
        hint.dismiss()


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

    def mouseDoubleClickEvent(self, event):
        event.accept()

    def enterEvent(self, event):
        super().enterEvent(event)
        if self.isEnabled():
            show_hint(self, self.toolTip())

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            show_hint(self, self.toolTip())

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            return True
        return super().event(event)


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
    QPushButton#introStep {{background:transparent; color:{ink}; text-align:left; padding:3px 0 3px 30px; border:1px solid transparent; font-size:14px; font-weight:600;}}
    QPushButton#introStep:checked, QPushButton#introStep:hover {{color:{focus};}}
    QPushButton#introStep:focus {{border-color:{focus};}}
    QLabel#introExample {{font-size:12px; font-weight:550;}}
    QLabel#priceDelta {{font-size:11px; font-weight:400; color:{muted};}}
    QPushButton#tag {{color:{focus}; background:{selected}; border:0; padding:5px 8px; font-size:12px;}}
    QPushButton#tag:hover {{background:{hover};}}
    QPushButton#secondary {{color:{focus}; border-color:{focus};}}
    QPushButton#danger {{color:{warning};}}
    QPushButton#action:hover {{border-color:{focus};}}
    QPushButton#categoryFilter {{min-width:122px; padding:9px 12px; text-align:center;}}
    QPushButton#categoryFilter::menu-indicator {{image:none; width:0;}}
    QMenu#categories {{background:{panel}; border:1px solid {border}; padding:4px;}}
    QMenu#categories::item {{padding:6px 16px 6px 18px; border-radius:4px;}}
    QMenu#categories::item:selected {{background:{selected};}}
    QMenu#categories::separator {{height:1px; background:{border}; margin:4px 6px;}}
    QMenu#categories::indicator {{width:12px; height:12px; left:8px;}}
    QMenu#categories::indicator:unchecked {{border:1px solid {muted}; border-radius:3px;}}
    QScrollArea, QWidget#searchBody, QWidget#settingsPage, QTabWidget::pane {{background:{bg};}}
    QTabWidget::pane {{border:1px solid {border};}}
    QProgressBar {{background:{panel}; border:0; border-radius:2px;}}
    QProgressBar::chunk {{background:{focus}; border-radius:2px;}}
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
    QLabel#beta {{font-size:10px; font-weight:700; color:{focus};}}
    QSplitter::handle {{background:{border};}}
    QSplitter::handle:hover, QSplitter::handle:pressed {{background:{focus};}}
    QHeaderView::section:hover {{background:{hover};color:{focus};}}
    QHeaderView::section:first {{padding-left:22px;}}
    QHeaderView::section {{padding:10px 14px 10px 6px; border-bottom:1px solid {border}; font-size:12px; color:{muted};}}
    QTabBar::tab {{padding:10px 8px; color:{muted}; border-bottom:2px solid transparent;}}
    QTabBar::tab:selected {{color:{ink}; border-bottom-color:{focus}; font-weight:600;}}
    QComboBox QAbstractItemView {{color:{ink};background:{panel};selection-background-color:{selected};selection-color:{ink};}}
    QComboBox::drop-down {{width:22px; border:0;}}
    QComboBox::down-arrow {{image:none;}}
    QCheckBox:disabled {{color:{muted};}}
    QCheckBox::indicator:unchecked:disabled {{background:{panel};border:1px solid {border};}}
    QCheckBox {{spacing:7px; border:1px solid transparent;}}
    QCheckBox::indicator:unchecked, QListWidget::indicator:unchecked {{width:15px; height:15px; border:1px solid {muted}; border-radius:3px; background:{bg};}}
    QLineEdit,QSpinBox {{placeholder-text-color:{muted};}}
    QScrollBar:vertical {{background:{bg}; width:10px; border:0; margin:0;}}
    QScrollBar::handle:vertical {{background:{border}; min-height:32px; border-radius:4px;}}
    QScrollBar::handle:vertical:hover {{background:{muted};}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0;}}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background:none;}}
    QLabel#desktopHint, QToolTip {{
        background:{panel}; color:{ink}; font-size:11px; padding:4px 7px;
        border:1px solid {border}; border-radius:6px;
    }}
    """
