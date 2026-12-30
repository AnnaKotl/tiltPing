"""Offline Desktop package checks. Only run executables built in this job."""

import json
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from importlib import metadata
from pathlib import Path

from desktop import sources

MAC = "macOS-arm64"
WINDOWS = "Windows-amd64"
REQUIRED = {
    "LICENSE",
    "NOTICE.md",
    "DISTRIBUTION.md",
    "components.json",
    "sources.json",
    "LGPL-3.0-only.txt",
    "GPL-3.0-only.txt",
    "Apache-2.0.txt",
    "MPL-2.0.txt",
    "qtbase-attributions.txt",
    "qtimageformats-attributions.txt",
    "pyside-attributions.txt",
    "Python.txt",
}


def revision(tag):
    if not tag:
        return {"tag": None, "source": "Local development build. Do not distribute."}
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected a release tag vX.Y.Z")

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    commit = git("rev-parse", "HEAD")
    if git("rev-parse", f"refs/tags/{tag}^{{commit}}") != commit or git(
        "status", "--porcelain"
    ):
        raise ValueError("Use a clean checkout at the requested tag")
    return {"tag": tag, "source": f"https://github.com/AnnaKotl/tiltPing/tree/{commit}"}


def packages():
    from packaging.requirements import Requirement

    for file in ("requirements.txt", "build.txt"):
        for line in Path("desktop", file).read_text().splitlines():
            if not line or line.startswith((" ", "-", "#")):
                continue
            req = Requirement(line.removesuffix("\\").strip())
            if req.marker and not req.marker.evaluate():
                continue
            dist = metadata.distribution(req.name)
            if not req.specifier.contains(dist.version):
                raise ValueError(f"Unexpected version: {dist.name} {dist.version}")
            yield dist


def notices(folder, release, target):
    from PySide6.QtCore import qVersion

    for name in ("LICENSE", "NOTICE.md", "DISTRIBUTION.md"):
        shutil.copyfile(name, folder / name)
    for parent in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        if (parent / "LICENSE.txt").is_file():
            shutil.copyfile(parent / "LICENSE.txt", folder / "Python.txt")
            break
    versions = {}
    for dist in packages():
        versions[dist.name] = dist.version
        if dist.name.lower().replace("_", "-") in ("pyside6-essentials", "shiboken6"):
            if dist.version != sources.QT or qVersion() != sources.QT:
                raise ValueError("Refresh Qt sources and review module licenses")
            continue
        if dist.name == "certifi" and dist.version != sources.CERTIFI:
            raise ValueError("Refresh certifi source")
        files = [
            f
            for f in dist.files
            if f.parts[0].endswith(".dist-info")
            and f.name.lower().startswith(("license", "copying", "notice", "authors"))
        ]
        if not files:
            raise ValueError(f"Missing license for {dist.name}")
        for file in files:
            name = file.name.removesuffix(".txt")
            shutil.copyfile(dist.locate_file(file), folder / f"{dist.name}-{name}.txt")
    # Homebrew builds may also bundle these standalone dylibs.
    if target == MAC and sys.base_prefix.startswith("/opt/homebrew/"):
        for package, filename in [
            ("xz", "COPYING.0BSD"),
            ("mpdecimal", "COPYRIGHT.txt"),
            ("zstd", "LICENSE"),
            ("openssl@3", "LICENSE.txt"),
            ("openssl@4", "LICENSE.txt"),
        ]:
            license_file = Path("/opt/homebrew/opt") / package / filename
            if license_file.is_file():
                shutil.copyfile(license_file, folder / f"{package}.txt")
    info = dict(
        release,
        target=target,
        python=platform.python_version(),
        qt=qVersion(),
        requirements_and_build_tools=versions,
    )
    (folder / "components.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8"
    )
    if missing := REQUIRED - {p.name for p in folder.iterdir() if p.stat().st_size}:
        raise ValueError(f"Missing license information: {sorted(missing)}")


def check_binary(path, target):
    with path.open("rb") as binary:
        if target == MAC:
            if binary.read(8) != bytes.fromhex("cffaedfe0c000001"):
                raise ValueError("Expected thin arm64 Mach-O")
        elif target == WINDOWS:
            if binary.read(2) != b"MZ":
                raise ValueError("Expected PE executable")
            binary.seek(60)
            binary.seek(int.from_bytes(binary.read(4), "little"))
            if binary.read(6) != b"PE\0\0\x64\x86":
                raise ValueError("Expected x64 PE")
        else:
            raise ValueError("Unsupported target")


def frozen_modules(binary):
    # The file manifest alone cannot show imports inside the executable.
    from PyInstaller.archive.readers import CArchiveReader

    embedded = CArchiveReader(str(binary)).open_embedded_archive("PYZ.pyz")
    modules = sorted({name.partition(".")[0] for name in embedded.toc})
    if {"setuptools", "_distutils_hack"}.intersection(modules):
        raise ValueError("Unexpected bundled build tools")
    return modules


def native_report(app, files, target):
    versions = {}
    for name in files:
        path = app / name
        if target == WINDOWS:
            if path.suffix.lower() in {".dll", ".pyd", ".exe"}:
                check_binary(path, target)
        elif (
            path.suffix in (".so", ".dylib")
            or path.name in ("tiltPing", "Python")
            or ".framework/Versions/" in name
            and path.name.startswith("Qt")
            and not path.suffix
        ):
            from PyInstaller.utils.osx import macosx_version_min

            check_binary(path, target)
            versions[name] = macosx_version_min(str(path))
    if target == MAC:
        minimum = max(versions.values())
        if minimum > (26, 0, 0):
            raise ValueError(
                "Review macOS support before raising the deployment target"
            )
        return {
            "macos_minimum": ".".join(map(str, minimum)),
            "deployment_targets": versions,
        }
    return {}


def inventory(app):
    result = {}
    for file in sorted(app.rglob("*")):
        if file.is_symlink():
            if not file.resolve(strict=True).is_relative_to(app.resolve()):
                raise ValueError("External symlink in bundle")
        elif file.is_file():
            name = file.relative_to(app).as_posix()
            if (
                any(
                    p.lower() in {".git", ".agents", ".local", "state", "secrets"}
                    for p in Path(name).parts
                )
                or re.search(
                    r"^(\.env|watch.*\.json$)|\.(session|sqlite|db|log|key|p12|pfx)|\.pem$",
                    file.name,
                    re.IGNORECASE,
                )
                and not name.endswith("/certifi/cacert.pem")
            ):
                raise ValueError("Unexpected local data in bundle")
            result[name] = sources.sha256(file)
    return result


def verify_archive(archive, app, folder, target, output):
    mac = target == MAC
    with zipfile.ZipFile(archive) as bundle:
        if bundle.testzip():
            raise ValueError("Corrupt package")
        if not mac:
            bundle.extractall(output)
    if mac:
        subprocess.run(["ditto", "-x", "-k", str(archive), str(output)], check=True)
    extracted = output / app.name
    files = inventory(extracted)
    if files != inventory(app):
        raise ValueError("File mismatch after extraction")
    root = extracted / ("Contents/Resources" if mac else "_internal")
    for file in folder.iterdir():
        if sources.sha256(root / "licenses" / file.name) != sources.sha256(file):
            raise ValueError(f"Changed notice: {file.name}")
    binary = extracted / ("Contents/MacOS/tiltPing" if mac else "tiltPing.exe")
    check_binary(binary, target)
    if mac:
        subprocess.run(
            ["codesign", "--verify", "--deep", "--strict", str(extracted)], check=True
        )
    report = native_report(extracted, files, target)
    report["frozen_module_roots"] = frozen_modules(binary)
    return binary, files, report
