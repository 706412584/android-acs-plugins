#!/usr/bin/env python3
"""校验一个插件目录：plugin.json + .cgp 必须一致且结构安全。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SEMVER_RE = re.compile(r"^\d+(?:\.\d+)*(?:[-+][0-9A-Za-z.-]+)?$")
MAX_BYTES = 20 * 1024 * 1024


def fail(message: str) -> int:
    print(f"错误：{message}", file=sys.stderr)
    return 1


def validate(directory: Path) -> int:
    if not directory.is_dir():
        return fail(f"{directory} 不是目录")
    manifest_path = directory / "plugin.json"
    if not manifest_path.is_file():
        return fail(f"{directory} 缺少 plugin.json")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as error:
        return fail(f"plugin.json 不是合法 JSON：{error}")

    plugin_id = str(manifest.get("id", "")).strip()
    if not ID_RE.fullmatch(plugin_id):
        return fail(f"plugin.json 的 id 不合法：{plugin_id!r}")
    if plugin_id != directory.name:
        return fail(f"目录名 {directory.name} 与 plugin.json id {plugin_id} 不一致")
    for field in ("name", "version", "description", "author", "main_class"):
        if not str(manifest.get(field, "")).strip():
            return fail(f"plugin.json 缺少 {field}")
    version = str(manifest["version"]).strip()
    if not SEMVER_RE.fullmatch(version):
        return fail(f"version 不是语义化版本：{version}")
    for field in ("name_zh", "description_zh"):
        if field in manifest and not isinstance(manifest[field], str):
            return fail(f"plugin.json 的 {field} 必须是字符串")

    packages = sorted(directory.glob("*.cgp"))
    if len(packages) != 1:
        return fail(f"{directory} 必须有且只有一个 .cgp（实际 {len(packages)} 个）")
    package = packages[0]
    size = package.stat().st_size
    if size > MAX_BYTES:
        return fail(f"{package.name} 超过 20MB 上限")

    try:
        with zipfile.ZipFile(package) as archive:
            names = archive.namelist()
            if "plugin.json" not in names:
                return fail(f"{package.name} 的 APK 根目录缺少 plugin.json")
            inner = json.loads(archive.read("plugin.json").decode("utf-8"))
            if inner.get("id") != plugin_id:
                return fail("APK 内 plugin.json 的 id 与目录清单不一致")
            if str(inner.get("version")) != version:
                return fail("APK 内 plugin.json 的 version 与目录清单不一致")
            for name in names:
                if name.startswith("/") or ".." in name.split("/"):
                    return fail(f"APK 内含不安全路径：{name}")
    except zipfile.BadZipFile as error:
        return fail(f"{package.name} 不是有效 APK/ZIP：{error}")

    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    print(f"OK {plugin_id} {version} {size} bytes sha256={digest}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    return validate(args.directory)


if __name__ == "__main__":
    sys.exit(main())