# Desktop distribution

[Source setup](SETUP.md#desktop) · [Software license](LICENSE) · [Scope and artwork](NOTICE.md)

A successful workflow produces **test artifacts**. It does not publish a release,
sign for a publisher or establish that a downloaded app will pass OS checks.
Use source setup if the release has no package for your platform.

## Verify a download

1. Open the [upstream release](https://github.com/AnnaKotl/tiltPing/releases) for the
   exact tag. Check the OS, CPU, signing status and limitations. A GitHub **Source code**
   link is a developer download. Choose the app ZIP, not the `-sources.zip` companion.
2. Get the matching `.sha256` from the trusted release. Compare the **entire** digest
   for the app filename before opening it. A checksum detects a changed download.
   It cannot authenticate a publisher if the download and checksum are both replaced.
3. Stop on a mismatch, unexpected publisher or OS block. Keep system protections on.
   Never run a command to remove quarantine, disable antivirus or bypass SmartScreen.
4. Extract the whole archive. On Windows keep `_internal` with the executable.
   On macOS keep the app bundle intact. Quit before replacing a previous version.
   Back up [local data](SETUP.md#desktop) separately.

In the download directory, replace `vX.Y.Z` with the tag. These commands print
the digest. Compare it with the corresponding line in the checksum file.

```powershell
Get-FileHash .\tiltPing-vX.Y.Z-Windows-amd64.zip -Algorithm SHA256
Get-AuthenticodeSignature .\tiltPing\tiltPing.exe | Format-List Status,SignerCertificate
```

```sh
shasum -a 256 tiltPing-vX.Y.Z-macOS-arm64.zip
codesign --verify --deep --strict tiltPing.app
spctl --assess --type execute --verbose=4 tiltPing.app
```

An ad hoc signature can pass the integrity check without identifying a developer.
For a notarized release also validate the stapled ticket with
`xcrun stapler validate tiltPing.app`.

## Corresponding source and notices

The app uses Qt, PySide6 Essentials and Shiboken under **LGPL-3.0-only**.
Copyright belongs to The Qt Company Ltd and the respective contributors.
The libraries are separate shared objects. You may replace them with compatible
modified versions and reverse engineer the combined work to debug those changes.
See [Qt's LGPL guidance](https://www.qt.io/development/open-source-lgpl-obligations)
and [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html).

In a package open `tiltPing/_internal/licenses/` on Windows or use **Show Package
Contents** and open `Contents/Resources/licenses/` on macOS.

- `LICENSE`, `NOTICE.md` and `DISTRIBUTION.md` describe tiltPing and redistribution.
  `components.json` identifies the app source commit for tagged builds, Python, Qt,
  dependency and build tool versions. A development build has no release identity.
- `LGPL-3.0-only.txt`, `GPL-3.0-only.txt`, Qt attribution extracts and individual
  notices accompany the libraries. Upstream notices include optional components
  and build tools. Presence of a notice alone does not indicate a runtime import.
- `sources.json` lists the upstream URLs and SHA-256 values. The companion contains
  Qt Base, SVG, Image Formats, PySide/Shiboken and certifi source archives. Keep
  this file available beside the app **in addition to** the exact tiltPing source
  and build scripts. Include any additional patches, build configuration and
  installation information needed for the actual binaries.

| Component | Terms to review |
| --- | --- |
| Qt Core, GUI, Widgets, Network, SVG, DBus where included, platform and image plugins | Check each module and plugin for the exact version, including embedded third-party code. No blanket LGPL assumption for new modules. |
| CPython and standard library | PSF and bundled notices. Verify native dependencies against the actual Python distribution. |
| Beautiful Soup, Soup Sieve, Telethon, pyaes | MIT |
| pyasn1, Segno | BSD-2-Clause, BSD-3-Clause respectively |
| typing-extensions, tzdata, rsa | PSF-2.0, Apache-2.0, Apache-2.0 respectively |
| certifi and CA bundle | [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/) |
| PyInstaller | [GPL with bootloader exception and separate runtime terms](https://pyinstaller.org/en/stable/license.html). Check hooks, too. |

### Replace or rebuild libraries

Work on a separate copy. Use the source commit in `components.json`, a clean
Python environment of the listed version and the [build steps](SETUP.md#build-and-verify).
For modified libraries, build ABI-compatible wheels from the corresponding
sources using [Qt for Python's build instructions](https://doc.qt.io/qtforpython-6/building_from_source/index.html).
Install those wheels into your own environment after installing the stock dependencies.
Keep the Python ABI, architecture, Qt modules and plugins consistent. Run
`python desktop_app.py --smoke-test` and then `python desktop_app.py` to use your build.

On Windows the shared libraries are under `_internal/PySide6` and
`_internal/shiboken6`. Replace the matching set together in a private test copy.
On macOS they are under `Contents/Frameworks`. Editing a signed app invalidates its
signature. Rebuild locally with `python -m desktop.package` using compatible
same-version replacements and the source cache. This creates a new ad hoc build.
For different versions update the pins, source hashes and notices in your fork.
Supply the actual changed sources if redistributing. Follow the [artwork terms](NOTICE.md).

## Build and release checks

1. Use a clean checkout and the [pinned build environment](SETUP.md#build-and-verify).
   Update hashes from the reviewed upstream files, including the pyaes source
   distribution. Check advisories for Python, packages, native libraries and Qt.
   Run the offline Desktop and packaging tests. Run the shared tests in a separate
   hosted environment. Keep personal state, credentials and signing keys out of builds.
2. Run `python -m desktop.sources --fetch` to populate `build/sources`. Without
   `--fetch` this verifies the cache offline. For release candidates use
   `python -m desktop.package --tag vX.Y.Z` on each target, with the local tag
   pointing to HEAD. Verify the remote tag separately. The [manual workflow](.github/workflows/desktop.yml)
   uses a tag when dispatched on that tag and builds a development package on branches.
3. Inspect `dist/tiltPing-<tag>-<platform>/`. The JSON file lists frozen module roots and
   hashes of regular files, excluding symlinks. Review changes in the frozen Python modules, shared
   libraries, plugins, minimum OS and licenses. The current Apple Silicon wheels
   contain Mach-O files targeting macOS 26 even though Qt Core targets 14.4.
   Windows x64 needs testing on a client OS. A hosted runner is insufficient.
4. **Hold distribution** until the exact native dependencies and their redistribution
   rights are accounted for. Review OpenSSL, SQLite, libffi, compression libraries,
   decimal runtime, Mesa software renderer if present, and
   [Microsoft runtimes](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files).
   Include any missing texts and sources. Confirm the Qt source matches the wheels,
   including vendor patches, and test replacement. Check rights to every asset.
5. For publisher builds use [Developer ID and notarization](https://developer.apple.com/developer-id/)
   or [Windows code signing](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options).
   Sign before final packaging, staple where applicable, then repeat archive checks,
   regenerate the inventory and compute checksums over the final bytes. Never reuse
   pre-signing hashes. The current workflow does not perform publisher signing.
6. Test the actual browser download on clean machines without Python or a developer
   environment. Record OS, architecture, security prompts and signature results.
   Check extraction, launch, first search, pause, restart, retained settings and
   removal. Use synthetic data and simulated alerts for automated tests.
7. With release approval, publish the matching source, app ZIP, companion, inventory,
   checksums, limitations and signing status together under a new immutable tag.
   Check each public asset URL against the exact tag, name, size and digest from
   a fresh download before enabling a download button. If a platform fails, omit
   its button. Withdraw a broken link and issue a new version instead of replacing
   files in place. Never link to expiring workflow artifacts.
