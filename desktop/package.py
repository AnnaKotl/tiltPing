"""Build on the target OS from a dedicated desktop environment."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from desktop import distribution, sources


def app_icon(mac, work):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    logo = QSvgRenderer("desktop/tiltping.svg")
    if not logo.isValid():
        raise ValueError("Missing or invalid desktop/tiltping.svg")
    folder = work / "tiltPing.iconset"
    folder.mkdir(exist_ok=True, parents=True)
    for size in (16, 32, 128, 256, 512) if mac else (256,):
        for factor in (1, 2) if mac else (1,):
            image = QImage(size * factor, size * factor, QImage.Format_ARGB32)
            image.fill(0)
            with QPainter(image) as painter:
                logo.render(painter)
            if not mac:
                if not image.save(str(work / "tiltPing.ico")):
                    raise RuntimeError("ICO encoder unavailable")
                return work / "tiltPing.ico"
            suffix = "@2x" if factor == 2 else ""
            image.save(str(folder / f"icon_{size}x{size}{suffix}.png"))
    subprocess.run(["iconutil", "-c", "icns", str(folder)], check=True)
    return work / "tiltPing.icns"


def build(tag=None):
    mac = sys.platform == "darwin"
    if mac and platform.machine() == "arm64":
        target = distribution.MAC
    elif sys.platform == "win32" and platform.machine().lower() == "amd64":
        target = distribution.WINDOWS
    else:
        raise SystemExit("Build on Apple Silicon macOS or x64 Windows.")
    release = distribution.revision(tag)
    stem = f"tiltPing-{tag or 'dev'}-{target}"
    dist = Path("dist") / stem
    if dist.exists() and tag:
        raise FileExistsError("Keep previous release candidates intact")
    Path("build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="build") as tmp:
        work = Path(tmp).resolve()
        folder = work / "licenses"
        folder.mkdir()
        files = work / "artifacts"
        files.mkdir()
        companion = files / f"{stem}-sources.zip"
        sources.companion(folder, companion)
        distribution.notices(folder, release, target)
        app = freeze(mac, work, folder)
        archive = files / f"{stem}.zip"
        if mac:
            subprocess.run(
                ["ditto", "-c", "-k", "--keepParent", str(app), str(archive)],
                check=True,
            )
        else:
            shutil.make_archive(
                str(archive.with_suffix("")), "zip", app.parent, app.name
            )
        program, manifest, native = distribution.verify_archive(
            archive, app, folder, target, work / "check"
        )
        subprocess.run(
            [str(program), "--smoke-test"],
            cwd=work / "check",
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            check=True,
            timeout=60,
        )
        report = files / f"{stem}.json"
        report.write_text(
            json.dumps(dict(release, target=target, files=manifest, **native), indent=2)
            + "\n",
            encoding="utf-8",
        )
        sums = "".join(
            f"{sources.sha256(path)}  {path.name}\n"
            for path in (archive, companion, report)
        )
        (files / f"{stem}.sha256").write_text(sums, encoding="ascii", newline="\n")
        dist.mkdir(parents=True, exist_ok=not tag)
        for file in files.iterdir():
            file.replace(dist / file.name)
        print(dist)
        print(sums)


def freeze(mac, work, folder):
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--specpath",
        str(work),
        "--distpath",
        str(work / "dist"),
        "--workpath",
        str(work / "work"),
        "--exclude-module",
        "setuptools",
        "--exclude-module",
        "_distutils_hack",
        "--add-data",
        f"{folder}{os.pathsep}licenses",
        "--icon",
        str(app_icon(mac, work)),
        "--name",
        "tiltPing",
        "--onedir",
        "--windowed",
        "--collect-data",
        "tzdata",
    ]
    if mac:
        args.extend(["--osx-bundle-identifier", "org.tiltping.desktop"])
        args.extend(["--target-arch", "arm64"])
    subprocess.run([*args, "desktop_app.py"], check=True)
    return work / "dist" / ("tiltPing.app" if mac else "tiltPing")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tag", help="Require a clean checkout of this exact local vX.Y.Z tag"
    )
    build(parser.parse_args().tag)
