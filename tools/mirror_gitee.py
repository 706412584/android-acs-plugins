#!/usr/bin/env python3
"""把 GitHub Release 附件同步到 Gitee 同名仓库。代码同步由 workflow 用 git push 完成。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

GITEE_API = "https://gitee.com/api/v5"


def _req(url: str, data: bytes | None = None, method: str | None = None,
         headers: dict[str, str] | None = None) -> bytes:
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{method or 'GET'} {url} 失败：HTTP {error.code} {error.read()[:400]!r}") from error


def gitee_releases(owner: str, repo: str, token: str) -> list[dict]:
    query = urllib.parse.urlencode({"access_token": token, "per_page": 100})
    return json.loads(_req(f"{GITEE_API}/repos/{owner}/{repo}/releases?{query}"))


def github_tags() -> list[str]:
    result = subprocess.run(
        ["gh", "release", "list", "--limit", "200", "--json", "tagName", "--jq", ".[].tagName"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [tag for tag in result.stdout.splitlines() if tag.strip()]


def github_assets(tag: str) -> list[tuple[str, str]]:
    result = subprocess.run(
        ["gh", "release", "view", tag, "--json", "assets", "--jq", ".assets[] | [.name, .url] | @tsv"],
        capture_output=True,
        text=True,
        check=True,
    )
    assets = []
    for line in result.stdout.splitlines():
        name, _, url = line.partition("\t")
        if name and url:
            assets.append((name, url))
    return assets


def ensure_release(
    owner: str, repo: str, token: str, tag: str, existing: list[dict], branch: str
) -> str:
    for release in existing:
        if release.get("tag_name") == tag:
            return str(release["id"])
    body = urllib.parse.urlencode(
        {
            "access_token": token,
            "tag_name": tag,
            "target_commitish": branch,
            "name": tag,
            "body": f"自动同步自 GitHub 仓库 {tag}",
        }
    ).encode()
    created = json.loads(_req(f"{GITEE_API}/repos/{owner}/{repo}/releases", data=body, method="POST"))
    return str(created["id"])


def existing_asset_names(owner: str, repo: str, token: str, release_id: str) -> set[str]:
    query = urllib.parse.urlencode({"access_token": token})
    detail = json.loads(_req(f"{GITEE_API}/repos/{owner}/{repo}/releases/{release_id}?{query}"))
    return {asset.get("name") for asset in detail.get("assets", [])}


def download_github_asset(url: str, dest: str, token: str) -> None:
    data = _req(url, headers={"Authorization": f"token {token}", "Accept": "application/octet-stream"})
    with open(dest, "wb") as stream:
        stream.write(data)


def upload_to_gitee(owner: str, repo: str, token: str, release_id: str, path: str, name: str) -> None:
    boundary = "----androidacspluginsmirror"
    content = open(path, "rb").read()
    body = b"".join(
        [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"access_token\"\r\n\r\n{token}\r\n".encode(),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n".encode(),
            content,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
    )
    _req(
        f"{GITEE_API}/repos/{owner}/{repo}/releases/{release_id}/attach_files",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", default="master")
    args = parser.parse_args()

    gitee_token = os.environ.get("GITEE_TOKEN", "")
    github_token = os.environ.get("GH_TOKEN", "")
    if not gitee_token:
        print("缺少 GITEE_TOKEN", file=sys.stderr)
        return 1

    tags = github_tags()
    if not tags:
        print("GitHub 侧还没有 release，跳过附件同步")
        return 0

    existing = gitee_releases(args.owner, args.repo, gitee_token)
    uploaded = skipped = 0
    for tag in tags:
        assets = github_assets(tag)
        if not assets:
            continue
        release_id = ensure_release(args.owner, args.repo, gitee_token, tag, existing, args.branch)
        present = existing_asset_names(args.owner, args.repo, gitee_token, release_id)
        for name, url in assets:
            if name in present:
                skipped += 1
                continue
            tmp = os.path.join("/tmp", name)
            download_github_asset(url, tmp, github_token)
            upload_to_gitee(args.owner, args.repo, gitee_token, release_id, tmp, name)
            os.remove(tmp)
            uploaded += 1
    print(f"完成：上传 {uploaded} 个，跳过 {skipped} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())