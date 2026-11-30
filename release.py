"""Publish a GitHub release with the Windows exe attached.

    python release.py                 # uses the version in stereobridge/__init__.py
    python release.py --tag v1.3.3    # explicit tag
    python release.py --notes-file notes.md

Two quirks this handles for you:
* GitHub silently ignores non-ASCII asset names, and an upload whose ``name``
  query parameter is non-ASCII ends up called ``default.exe``.  So the file is
  uploaded as ``DualBTStereo.exe`` and given a Chinese *label* instead.
* A 60 MB POST through urllib dies with SSLEOF; curl with HTTP/1.1 and
  ``Expect:`` disabled is reliable, so that is what we shell out to.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
REPO = "kenneykun/dual-bt-stereo"
ASSET_NAME = "DualBTStereo.exe"
CURL = shutil.which("curl") or r"C:\Windows\System32\curl.exe"


def version() -> str:
    text = (ROOT / "stereobridge" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def token_from_git() -> str:
    proc = subprocess.run(["git", "credential", "fill"],
                          input=b"protocol=https\nhost=github.com\n\n",
                          capture_output=True)
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("password="):
            return line[len("password="):]
    raise SystemExit("no stored GitHub credential (run `git push` once)")


def api(url: str, token: str, method: str = "GET", data: bytes | None = None,
        ctype: str = "application/json"):
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("User-Agent", "dsh-release")
    req.add_header("Accept", "application/vnd.github+json")
    if data is not None:
        req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.status, resp.read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default=f"v{version()}")
    ap.add_argument("--notes-file", default=None)
    ap.add_argument("--exe", default=str(ROOT / "dist" / "双蓝牙立体声.exe"))
    args = ap.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        print(f"missing {exe} — run build.py first")
        return 1
    token = token_from_git()

    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8")
    else:
        notes = (ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8") \
            if (ROOT / "RELEASE_NOTES.md").exists() else f"版本 {args.tag}"

    # create the release if it is not there yet
    try:
        rel = json.loads(api(
            f"https://api.github.com/repos/{REPO}/releases/tags/{args.tag}",
            token)[1])
        print(f"release {args.tag} already exists (id={rel['id']})")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        payload = json.dumps({
            "tag_name": args.tag, "target_commitish": "main",
            "name": args.tag, "body": notes,
            "draft": False, "prerelease": False,
        }, ensure_ascii=False).encode("utf-8")
        _, raw = api(f"https://api.github.com/repos/{REPO}/releases", token,
                     "POST", payload, "application/json; charset=utf-8")
        rel = json.loads(raw)
        print(f"created release {args.tag} (id={rel['id']})")

    # drop an earlier copy so re-publishing is idempotent
    for a in rel.get("assets", []):
        if a["name"] == ASSET_NAME:
            api(a["url"], token, "DELETE")
            print(f"removed previous {ASSET_NAME}")

    base = rel["upload_url"].split("{")[0]
    url = f"{base}?name={urllib.parse.quote(ASSET_NAME, safe='')}"
    cfg = Path(tempfile.gettempdir()) / "gh_release.cfg"
    cfg.write_text(
        'header = "Authorization: Bearer ' + token + '"\n'
        'header = "Content-Type: application/octet-stream"\n'
        'header = "User-Agent: dsh-release"\n'
        'header = "Accept: application/vnd.github+json"\n',
        encoding="ascii")
    try:
        size_mb = exe.stat().st_size / 1024 / 1024
        print(f"uploading {exe.name} as {ASSET_NAME} ({size_mb:.1f} MB) ...")
        proc = subprocess.run(
            [CURL, "--config", str(cfg), "-sS", "-X", "POST",
             "--http1.1", "-H", "Expect:", "--data-binary", f"@{exe}",
             "-w", "%{http_code}", url], capture_output=True, timeout=1800)
    finally:
        cfg.unlink(missing_ok=True)
    code = proc.stdout.decode("utf-8", "replace").strip()[-3:]
    if code not in ("200", "201"):
        print(f"upload failed: http {code} {proc.stderr.decode()[:200]}")
        return 2

    rel = json.loads(api(
        f"https://api.github.com/repos/{REPO}/releases/tags/{args.tag}", token)[1])
    asset = next(a for a in rel["assets"] if a["name"] == ASSET_NAME)
    label = f"双蓝牙立体声 / Dual Bluetooth Stereo {args.tag} (Windows x64)"
    api(asset["url"], token, "PATCH",
        json.dumps({"label": label}, ensure_ascii=False).encode("utf-8"),
        "application/json; charset=utf-8")

    print(f"done: {rel['html_url']}")
    print(f"      asset {ASSET_NAME} ({asset['size'] / 1024 / 1024:.1f} MB)")
    print(f"      {asset['browser_download_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
