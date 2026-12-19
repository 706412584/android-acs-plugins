#!/usr/bin/env python3
"""扫描 plugins/<id>/，从 .cgp 内清单生成 index.json，并上传 Release 资产。

用法：
    python tools/build_index.py --upload
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = ROOT / "plugins"
VERIFIED = ROOT / ".github" / "verified-plugins.txt"
INDEX = ROOT / "index.json"
CHECKSUMS = ROOT / "checksums.txt"
TAG = "plugins-v1"
REPO = os.environ.get("GITHUB_REPOSITORY", "706412584/android-acs-plugins")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def updated_at(directory: Path) -> str:
    result = subprocess.run(
        ["git", "log", "-1", "--format=%cI", "--", str(directory.relative_to(ROOT))],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def verified_ids() -> set[str]:
    if not VERIFIED.is_file():
        return set()
    return {
        line.strip()
        for line in VERIFIED.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def read_manifest(package: Path) -> dict:
    with zipfile.ZipFile(package) as archive:
        return json.loads(archive.read("plugin.json").decode("utf-8"))


def build_entries() -> list[dict]:
    trusted = verified_ids()
    entries = []
    for directory in sorted(PLUGINS.iterdir()):
        if not directory.is_dir():
            continue
        packages = sorted(directory.glob("*.cgp"))
        if len(packages) != 1:
            raise SystemExit(f"{directory} 必须有且只有一个 .cgp")
        package = packages[0]
        manifest = read_manifest(package)
        plugin_id = str(manifest.get("id", "")).strip()
        if plugin_id != directory.name:
            raise SystemExit(f"{directory} 与包内 id {plugin_id} 不一致")
        entry = {
            "id": plugin_id,
            "name": manifest.get("name", plugin_id),
            "description": manifest.get("description", ""),
            "version": manifest.get("version", ""),
            "publisher": manifest.get("author", ""),
            "category": manifest.get("category", ""),
            "homepage": f"https://github.com/{REPO}",
            "architectures": manifest.get("architectures", []),
            "permissions": manifest.get("permissions", []),
            "downloadUrl": f"https://github.com/{REPO}/releases/download/{TAG}/{package.name}",
            "sha256": sha256_of(package),
            "sizeBytes": package.stat().st_size,
            "minAppVersionCode": int(manifest.get("min_app_version_code", 0) or 0),
            "trust": "verified" if plugin_id in trusted else "community",
            "updatedAt": updated_at(directory),
        }
        for index_key, manifest_key in (("nameZh", "name_zh"), ("descriptionZh", "description_zh")):
            value = str(manifest.get(manifest_key, "") or "").strip()
            if value:
                entry[index_key] = value
        entries.append(entry)
    return entries


def upload(packages: list[Path]) -> None:
    subprocess.run(
        ["gh", "release", "view", TAG, "--repo", REPO],
        check=False,
        capture_output=True,
    )
    if subprocess.run(
        ["gh", "release", "view", TAG, "--repo", REPO], capture_output=True
    ).returncode != 0:
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                TAG,
                "--repo",
                REPO,
                "--title",
                TAG,
                "--notes",
                "AndroidIDE-ACS 插件市场资产",
            ],
            check=True,
        )
    for package in packages:
        subprocess.run(
            ["gh", "release", "upload", TAG, str(package), "--clobber", "--repo", REPO],
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upload", action="store_true", help="上传 .cgp 到 Release")
    args = parser.parse_args()

    entries = build_entries()
    INDEX.write_text(
        json.dumps({"schemaVersion": 1, "plugins": entries}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    packages = sorted(
        path for directory in PLUGINS.iterdir() if directory.is_dir() for path in directory.glob("*.cgp")
    )
    CHECKSUMS.write_text(
        "".join(f"{sha256_of(package)}  {package.name}\n" for package in packages),
        encoding="utf-8",
    )
    if args.upload:
        upload(packages + [CHECKSUMS])
    print(f"生成 {len(entries)} 个插件条目 → {INDEX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())