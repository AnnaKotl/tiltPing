"""Build on the target OS from a dedicated desktop environment."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def app_icon(mac):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    logo = QSvgRenderer("desktop/tiltping.svg")
    folder = Path("build/tiltPing.iconset")
    folder.mkdir(exist_ok=True, parents=True)
    for size in (16, 32, 128, 256, 512) if mac else (256,):
        for factor in (1, 2) if mac else (1,):
            image = QImage(size * factor, size * factor, QImage.Format_ARGB32)
            image.fill(0)
            with QPainter(image) as painter:
                logo.render(painter)
            if not mac:
                if not image.save("build/tiltPing.ico"):
                    raise RuntimeError("ICO encoder unavailable")
                return "build/tiltPing.ico"
            suffix = "@2x" if factor == 2 else ""
            image.save(str(folder / f"icon_{size}x{size}{suffix}.png"))
    subprocess.run(["iconutil", "-c", "icns", str(folder)], check=True)
    return "build/tiltPing.icns"


def build():
    mac = sys.platform == "darwin"
    if not mac and sys.platform != "win32":
        raise SystemExit("Use macOS or Windows for native packages.")
    dist = Path("dist")
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--specpath",
        "build",
        "--icon",
        str(Path(app_icon(mac)).resolve()),
        "--name",
        "tiltPing",
        "--onedir",
        "--windowed",
        "--collect-data",
        "tzdata",
    ]
    if mac:
        args.extend(["--osx-bundle-identifier", "org.tiltping.desktop"])
    subprocess.run([*args, "desktop_app.py"], check=True)
    app = dist / ("tiltPing.app" if mac else "tiltPing")
    program = app / ("Contents/MacOS/tiltPing" if mac else "tiltPing.exe")
    subprocess.run(
        [str(program), "--smoke-test"],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=60,
    )
    name = "macOS" if mac else "Windows"
    stem = dist / f"tiltPing-{name}-{platform.machine().lower()}"
    target = stem.with_suffix(".zip")
    if mac:
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(target)], check=True)
    else:
        shutil.make_archive(str(stem), "zip", dist, app.name)
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    stem.with_suffix(".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(target, digest)


if __name__ == "__main__":
    build()
