"""Prepare matching upstream source archives and Qt notices for Desktop builds."""

import argparse
import hashlib
import json
import posixpath
import shutil
import tarfile
import urllib.request
import zipfile
from pathlib import Path

QT = "6.12.1"
CERTIFI = "2026.11.20"
CACHE = Path("build/sources")
BASE = "https://download.qt.io/archive/qt/6.12/6.12.1/submodules/"
SOURCES = {
    BASE
    + "qtbase-everywhere-src-6.12.1.tar.xz": "cd837bb9fd631e20439a04eaa0c2f252f19ad92fdf5adf10229d0fbc2fab2d53",
    BASE
    + "qtimageformats-everywhere-src-6.12.1.tar.xz": "20a40732228cf0734c5b2335d4a816c1cab97dcdcc6d13073c0b1065e1c6c608",
    BASE
    + "qtsvg-everywhere-src-6.12.1.tar.xz": "6a7157a9a0556a129ae6582c7fbe57a0d6c0b83083cfcbd38d5d4a93b30c46e1",
    "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/"
    "pyside-setup-everywhere-src-6.12.1.tar.xz": "0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300",
    "https://files.pythonhosted.org/packages/51/33/4cd27639502f010084bcef7a2036391dd637439901341ce1a530f36f6e51/"
    "certifi-2026.11.20.tar.gz": "af1cb240a8133f105aa52684a3a3258339d7f2fd0bd4e2812698ff5cf5588c4e",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archives(fetch=False):
    for url, expected in SOURCES.items():
        path = CACHE / url.rsplit("/", 1)[1]
        if fetch and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".part")
            with (
                urllib.request.urlopen(url, timeout=90) as response,
                temp.open("wb") as out,
            ):
                if not response.url.startswith("https://"):
                    raise ValueError("Insecure source redirect")
                shutil.copyfileobj(response, out)
            if sha256(temp) != expected:
                raise ValueError(f"Source checksum mismatch: {path.name}")
            temp.replace(path)
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(
                f"Missing or changed {path}. Check it and run python -m desktop.sources --fetch"
            )
        yield path


def qt_notices(source, folder):
    # Read only regular files in the pinned archives. Never extract tar paths.
    files = {}
    with tarfile.open(source, "r|xz") as archive:
        for member in archive:
            name = member.name.partition("/")[2]
            if not member.isfile() or not name.startswith(
                ("src/", "sources/shiboken6/", "LICENSES/")
            ):
                continue
            if name.startswith(("src/test", "src/3rdparty/wayland/")):
                continue
            base = name.split("/")[-1].lower()
            if any(
                k in base
                for k in (
                    "licen",
                    "copy",
                    "qt_attribution",
                    "psf-",
                    "bufferprocs_py37.h",
                    "ftl.txt",
                )
            ) or name.startswith("LICENSES/"):
                files[name] = archive.extractfile(member).read()
    if source.name.startswith("qtbase-"):
        for ident in (
            "LGPL-3.0-only",
            "GPL-3.0-only",
            "Apache-2.0",
            "MPL-2.0",
            "Unicode-3.0",
            "CC0-1.0",
            "LicenseRef-Lcs-Telegraphics",
        ):
            (folder / f"{ident}.txt").write_bytes(files[f"LICENSES/{ident}.txt"])
    sections = []
    for path, data in sorted(files.items()):
        if not path.endswith("/qt_attribution.json"):
            continue
        entries = json.loads(data, strict=False)
        for item in entries if isinstance(entries, list) else [entries]:
            sections.append(json.dumps(item, ensure_ascii=False, indent=2))
            licenses = [item["LicenseFile"]] if "LicenseFile" in item else []
            if item["Id"] == "libjpeg":
                licenses += ["LICENSE", "COPYRIGHT.txt", "ijg-license.txt"]
            if item["Id"] == "freetype":
                licenses.append("docs/FTL.TXT")
            for filename in licenses:
                key = posixpath.normpath(
                    posixpath.join(posixpath.dirname(path), filename)
                )
                sections.append(files[key].decode("utf-8"))
    if sections:
        (folder / (source.name.split("-")[0] + "-attributions.txt")).write_text(
            "\n\n".join(sections), encoding="utf-8"
        )


def companion(folder, target):
    index = json.dumps(SOURCES, indent=2) + "\n"
    (folder / "sources.json").write_text(index, encoding="utf-8")
    with zipfile.ZipFile(target, "w") as bundle:
        bundle.writestr("sources.json", index)
        for path in archives():
            bundle.write(path, path.name)
            if path.suffix == ".xz":
                qt_notices(path, folder)
    with zipfile.ZipFile(target) as bundle:
        if bundle.testzip():
            raise ValueError("Corrupt upstream source bundle")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="Download missing files over HTTPS"
    )
    for source in archives(parser.parse_args().fetch):
        print("Verified", source.name)
