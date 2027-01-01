"""User-initiated, read-only version check. Installation stays with the user."""

import http.client
import json
from pathlib import Path
import re
import ssl
import sys

import certifi
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout
from desktop.i18n import t
from desktop.runner import background
from desktop.ui import button, label, line


def version(tag):
    if isinstance(tag, str) and re.fullmatch(r"v\d{1,6}\.\d{1,6}\.\d{1,6}", tag, re.ASCII):
        return tuple(map(int, tag[1:].split(".")))


def installed():
    if getattr(sys, "frozen", False):
        try:
            data = json.loads(
                (Path(sys._MEIPASS) / "licenses" / "components.json").read_text(encoding="utf-8")
            )
            if version(data.get("tag")):
                return data["tag"]
        except (ValueError, OSError):
            pass
    return "dev"


def latest():
    conn = http.client.HTTPSConnection(
        "api.github.com", timeout=10, context=ssl.create_default_context(cafile=certifi.where())
    )
    try:
        conn.request(
            "GET",
            "/repos/AnnaKotl/tiltPing/releases/latest",
            headers={"User-Agent": "tiltPing-Desktop", "Accept": "application/vnd.github+json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            return None
        data = json.loads(response.read(256000))
        tag = data["tag_name"]
        if not version(tag) or data.get("draft") or data.get("prerelease"):
            return None
        target = {"darwin": "macOS-arm64", "win32": "Windows-amd64"}.get(sys.platform)
        package = any(
            a.get("name") == f"tiltPing-{tag}-{target}.zip" for a in data.get("assets", [])
        )
        return tag, (data.get("body") or "")[:3000], package
    finally:
        conn.close()


class UpdateDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("tiltPing")
        self.resize(495, 340)
        layout = QVBoxLayout(self)
        self.title = label(t("Перевіряю оновлення…"), "section")
        layout.addWidget(self.title)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        layout.addWidget(self.notes)
        self.link = button(t("Перейти до випуску ↗"), self.open_release, "primary")
        self.link.hide()
        layout.addLayout(line(None, button(t("Закрити"), self.reject), self.link))
        self.future = background(latest)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(150)

    def poll(self):
        if not self.future.done():
            return
        self.timer.stop()
        result = self.future.result()
        if not result:
            self.title.setText(t("Не вдалося перевірити оновлення. Спробуй пізніше."))
            return
        self.tag, notes, package = result
        current = version(installed())
        if current and version(self.tag) <= current:
            message = t("Оновлень немає")
        elif not package:
            message = t("Випуск {tag} · пакета для цієї ОС немає", tag=self.tag)
        elif current:
            message = t("Доступне оновлення {tag}", tag=self.tag)
        else:
            message = t("Останній випуск · {tag}", tag=self.tag)
        self.title.setText(message)
        self.notes.setPlainText(notes)
        self.link.show()

    def open_release(self):
        QDesktopServices.openUrl(
            QUrl("https://github.com/AnnaKotl/tiltPing/releases/tag/" + self.tag)
        )
