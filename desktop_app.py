"""Windowed launcher. No shared bot configuration or listener."""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from desktop import core, network
from desktop.i18n import t


def main():
    os.umask(0o077)
    if "--probe" in sys.argv:
        return network.probe()

    from PySide6.QtCore import QLockFile, QSettings, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from desktop.window import Window

    app = QApplication([sys.argv[0]])
    app.setApplicationName("tiltPing")
    from desktop.ui import DesktopStyle

    app.setStyle(DesktopStyle())
    app.setPalette(app.style().standardPalette())
    smoke = "--smoke-test" in sys.argv
    temp = tempfile.TemporaryDirectory() if smoke else None
    folder = Path(temp.name) if smoke else core.data_dir()
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        settings = QSettings(str(folder / "appearance.ini"), QSettings.IniFormat)
        from desktop.i18n import set_language

        set_language(settings.value("language", "uk"))
        lock = QLockFile(str(folder / "instance.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            QMessageBox.information(
                None, "tiltPing", t("Перевір, чи tiltPing уже відкрито та чи доступна папка даних.")
            )
            return 1
        db = core.database(folder / "searches.sqlite3")
    except (OSError, sqlite3.Error):
        if not smoke:
            QMessageBox.critical(None, "tiltPing", t("Не вдалося відкрити локальну базу пошуків."))
        return 1
    try:
        window = Window(db, settings)
        app.aboutToQuit.connect(window.shutdown)
        if smoke:
            from desktop.chat_dialogs import qr_image

            if qr_image("tg://login?token=synthetic").isNull():
                return 1
            window.timer.stop()
            ident = core.save(
                db, core.criteria("iPhone 17 Pro", "256 GB", "case", "38000", ["olx"], 15)
            )
            core.toggle(db, ident)
            window.reload()
            if window.ident != ident:
                return 1
            QTimer.singleShot(250, window.close)
        if not smoke:
            window.enable_tray()
        window.show()
        if not smoke and not window.ident and not settings.value("introduced",False,type=bool):
            QTimer.singleShot(0,window.welcome)
        return app.exec()
    finally:
        db.close()
        lock.unlock()
        if temp:
            temp.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
