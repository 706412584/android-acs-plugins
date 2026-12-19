#!/usr/bin/env python3
"""把 GitHub Release 附件同步到 Gitee 同名仓库。代码同步由 workflow 用 git push 完成。"""
from __future__ import annotations

import argparse
import hashlib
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


def github_repo() -> str:
    result = subprocess.run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def github_assets(tag: str, repo: str) -> list[tuple[str, int, str, str]]:
    result = subprocess.run(
        [
            "gh", "api", f"repos/{repo}/releases/tags/{tag}", "--jq",
            '.assets[] | [.name, .size, (.digest // ""), .url] | @tsv',
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assets = []
    for line in result.stdout.splitlines():
        name, size, digest, url = line.split("\t", 3)
        if name and url:
            assets.append((name, int(size or 0), digest, url))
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


def existing_assets(owner: str, repo: str, token: str, release_id: str) -> dict[str, dict]:
    query = urllib.parse.urlencode({"access_token": token})
    detail = json.loads(
        _req(f"{GITEE_API}/repos/{owner}/{repo}/releases/{release_id}/attach_files?{query}")
    )
    return {str(asset.get("name")): asset for asset in detail if asset.get("name")}


def download_github_asset(url: str, dest: str, token: str) -> None:
    data = _req(url, headers={"Authorization": f"token {token}", "Accept": "application/octet-stream"})
    with open(dest, "wb") as stream:
        stream.write(data)


def delete_gitee_asset(owner: str, repo: str, token: str, release_id: str, asset_id: str) -> None:
    query = urllib.parse.urlencode({"access_token": token})
    _req(
        f"{GITEE_API}/repos/{owner}/{repo}/releases/{release_id}/attach_files/{asset_id}?{query}",
        method="DELETE",
    )


def gitee_asset_sha256(url: str) -> str | None:
    try:
        data = _req(url, headers={"User-Agent": "android-acs-mirror"})
    except Exception:
        return None
    return hashlib.sha256(data).hexdigest()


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

    gh_repo = github_repo()
    existing = gitee_releases(args.owner, args.repo, gitee_token)
    uploaded = skipped = 0
    for tag in tags:
        assets = github_assets(tag, gh_repo)
        if not assets:
            continue
        release_id = ensure_release(args.owner, args.repo, gitee_token, tag, existing, args.branch)
        present = existing_assets(args.owner, args.repo, gitee_token, release_id)
        for name, size, digest, url in assets:
            current = present.get(name)
            replace = current is None
            if current is not None:
                gitee_size = current.get("size") or 0
                if gitee_size != size:
                    replace = True
                else:
                    # Gitee API 偶尔把大小报成 0，大小相同也不能保证内容没变：
                    # 以下载后的 sha256 与 GitHub digest 为准。
                    remote_sha = gitee_asset_sha256(str(current.get("browser_download_url", "")))
                    expected = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
                    replace = remote_sha is not None and expected is not None and remote_sha != expected
            if not replace:
                skipped += 1
                continue
            tmp = os.path.join("/tmp", name)
            download_github_asset(url, tmp, github_token)
            if current is not None:
                asset_id = current.get("id")
                if asset_id is None:
                    os.remove(tmp)
                    raise RuntimeError(f"Gitee 附件 {name} 缺少 id，无法替换")
                delete_gitee_asset(args.owner, args.repo, gitee_token, release_id, str(asset_id))
            upload_to_gitee(args.owner, args.repo, gitee_token, release_id, tmp, name)
            os.remove(tmp)
            uploaded += 1
    print(f"完成：上传 {uploaded} 个，跳过 {skipped} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())