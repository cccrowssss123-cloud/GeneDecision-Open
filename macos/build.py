"""Build a local, ad-hoc signed Apple Silicon app from an already reviewed wheel.

Use a clean, redistributable standalone CPython 3.12 prefix (statically linked
python executable). Never copy a development environment or site-packages as
a whole. The caller supplies matching 3.12 arm64 Pydantic dependencies.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ("annotated_types", "typing_extensions", "typing_inspection", "pydantic", "pydantic_core")
STATIC = {"app.js", "common.js", "discovery.js", "review.js", "mark.svg", "style.css", "index.html"}


def copy_file(source, dest, executable=False):
    if source.is_symlink() or not source.is_file() or dest.exists():
        raise ValueError("unexpected source or destination")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    dest.chmod(0o755 if executable else 0o644)


def dependencies(dest):
    versions = []
    for package in PACKAGES:
        distribution = importlib.metadata.distribution(package)
        versions.append(package + " " + distribution.version)
        for rel in distribution.files:
            path = Path(rel)
            if path.is_absolute() or ".." in path.parts or "__pycache__" in path.parts:
                continue
            if path.parts[0] not in {package, package + ".py"}:
                if not (path.parts[0].endswith(".dist-info") and
                        (path.name in ("METADATA", "WHEEL") or "licenses" in path.parts)):
                    continue
            elif path.suffix not in (".py", ".pyi", ".so", ".typed"):
                continue
            copy_file(Path(distribution.locate_file(rel)), dest / path, path.suffix == ".so")
    return versions


def engine(resources, prefix, wheel):
    base = resources / "Engine"
    stdlib = base / "lib/python3.12"
    packages = stdlib / "site-packages"
    python = base / "bin/python3.12"
    copy_file(prefix / "bin/python3.12", python, executable=True)
    origin = prefix / "lib/python3.12"
    for file in origin.rglob("*.py"):
        relative = file.relative_to(origin)
        if any(p in {"test", "tests", "ensurepip", "idlelib", "tkinter", "turtledemo", "venv",
                     "site-packages", "__pycache__"} for p in relative.parts):
            continue
        if file.name in ("usercustomize.py", "sitecustomize.py") or file.name.startswith("_sysconfigdata_"):
            continue
        copy_file(file, stdlib / relative)
    # Relocate the standalone runtime without recording the builder's private path.
    for config in origin.glob("_sysconfigdata_*.py"):
        source = config.read_text(encoding="utf-8").replace(str(prefix), "__APP_PREFIX__")
        if "/Users/" in source:
            raise ValueError("nonrelocatable build configuration")
        source += ("\nimport sys\nfor _key, _value in build_time_vars.items():\n"
                   "    if isinstance(_value, str):\n"
                   "        build_time_vars[_key] = _value.replace('__APP_PREFIX__', sys.prefix)\n")
        (stdlib / config.name).write_text(source, encoding="utf-8")
    (stdlib / "lib-dynload").mkdir(exist_ok=True)
    (stdlib / "lib-dynload/.keep").touch()
    copy_file(origin / "LICENSE.txt", stdlib / "LICENSE.txt")
    versions = dependencies(packages)
    static = set()
    with zipfile.ZipFile(wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = Path(entry.filename)
            if path.is_absolute() or ".." in path.parts or not (
                    path.parts[0] == "genedecision" or path.parts[0].endswith(".dist-info")):
                raise ValueError("unexpected wheel file")
            if path.parts[0] == "genedecision" and path.suffix not in (
                    ".py", ".txt", ".json", ".js", ".css", ".svg", ".html"):
                raise ValueError("unexpected package asset")
            output = packages / path
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as handle:
                handle.write(archive.read(entry))
            if path.parent.as_posix() == "genedecision/workbench/static":
                static.add(path.name)
                copy_file(output, resources / "Interface" / path.name)
    if static != STATIC:
        raise ValueError("interface file set differs from expected files")
    copy_file(HERE.parent / "LICENSE", resources / "LICENSE")
    (resources / "Components.txt").write_text(
        "GeneDecision\nBundled CPython 3.12 and libraries. See Engine/lib/python3.12/LICENSE.txt "
        "and individual .dist-info/licenses folders.\n" + "\n".join(versions) + "\n", encoding="utf-8")
    subprocess.run([python, "-I", "-B", "-c",
                    "import sqlite3, genedecision.workbench.service, genedecision.workbench.report"],
                   cwd=base, check=True)
    return python


def build(args, stage, folder):
    contents = stage / "Contents"
    resources = contents / "Resources"
    binary = contents / "MacOS/GeneDecision"
    binary.parent.mkdir(parents=True)
    info = dict(
        CFBundleName="GeneDecision", CFBundleDisplayName="GeneDecision", CFBundleVersion="1",
        CFBundleShortVersionString="1.0.0", CFBundlePackageType="APPL", CFBundleExecutable="GeneDecision",
        CFBundleIdentifier="org.genedecision.local-workbench", CFBundleDevelopmentRegion="zh-Hans",
        CFBundleLocalizations=["zh-Hans", "en"], NSHighResolutionCapable=True,
        NSPrincipalClass="NSApplication", LSMinimumSystemVersion="13.0",
        NSHumanReadableCopyright="GeneDecision · MIT License",
    )
    python = engine(resources, args.python_prefix.resolve(), args.wheel.resolve())
    if args.icon:
        copy_file(args.icon, resources / "GeneDecision.icns")
        info["CFBundleIconFile"] = "GeneDecision"
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    swift = ["swiftc", "-O", "-swift-version", "5", "-module-cache-path", str(folder / "swift"),
             "-target", "arm64-apple-macosx13.0", "-framework", "AppKit", "-framework", "WebKit",
             str(HERE / "main.swift"), str(HERE / "Engine.swift"), "-o", str(binary)]
    if args.check_ui:
        swift += ["-D", "CHECK_UI"]
        copy_file(HERE.parent / "tests/browser/native-check.js", resources / "native-check.js")
        info["CFBundleIdentifier"] = "org.genedecision.synthetic-check"
        info["CFBundleName"] = "GeneDecision Test"
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(swift, check=True)
    for file in [python, *resources.rglob("*.so"), stage]:
        subprocess.run(["codesign", "--force", "--sign", "-", "--timestamp=none", file], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", stage], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--python-prefix", type=Path, required=True)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--icon", type=Path)
    parser.add_argument("--check-ui", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.platform != "darwin":
        raise SystemExit("Requires macOS and Python 3.12")
    output = args.output.resolve()
    if output.exists() or args.output.is_symlink() or output.suffix != ".app":
        raise SystemExit("Specify a new .app destination")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".gd-build-") as name:
        folder = Path(name)
        os.environ.update(TMPDIR=name, CLANG_MODULE_CACHE_PATH=str(folder / "clang"),
                          SWIFT_MODULECACHE_PATH=str(folder / "swift"))
        stage = folder / output.name
        build(args, stage, folder)
        stage.rename(output)


if __name__ == "__main__":
    main()
