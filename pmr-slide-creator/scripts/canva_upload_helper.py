#!/usr/bin/env python3
"""
Canva Upload & Manifest Helper for pmr-slide-creator / pmr-slide-auditor.
1. upload: Streams raw file bytes via HTTP POST (Content-Type: application/octet-stream)
   to a single-use upload_url from canva_canva:create-upload-url.
2. bind-manifest: Atomically writes/updates canva_manifest.json in a project directory.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_BRAND_KIT_ID = "{{CANVA_BRAND_KIT_ID}}"


def cmd_upload(args: argparse.Namespace) -> None:
    file_path = Path(args.file).expanduser().resolve()
    if not file_path.is_file():
        print(f"ERROR: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    upload_url = args.upload_url
    if not upload_url and args.upload_url_env:
        upload_url = os.environ.get(args.upload_url_env, "")
    if not upload_url:
        print("ERROR: Provide --upload-url or --upload-url-env.", file=sys.stderr)
        sys.exit(1)

    data = file_path.read_bytes()
    req = urllib.request.Request(
        upload_url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body)
                print(json.dumps(parsed, ensure_ascii=False, indent=2))
            except json.JSONDecodeError:
                print(body)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"ERROR: Canva upload HTTP {e.code}: {err_body[:500]}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"ERROR: Canva upload network failure: {e.reason}", file=sys.stderr)
        sys.exit(1)


def cmd_bind_manifest(args: argparse.Namespace) -> None:
    project_dir = Path(args.project_dir).expanduser().resolve()
    project_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = project_dir / "canva_manifest.json"

    manifest: dict[str, str] = {
        "canva_design_id": "",
        "canva_folder_id": "",
        "canva_folder_name": "",
        "brand_kit_id": DEFAULT_BRAND_KIT_ID,
        "edit_url": "",
        "view_url": "",
        "source_pptx": "",
        "import_method": "",
        "last_synced_at": "",
    }
    if manifest_path.is_file():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                manifest.update(existing)
        except json.JSONDecodeError:
            pass

    updates = {
        "canva_design_id": args.design_id,
        "canva_folder_id": args.folder_id,
        "canva_folder_name": args.folder_name,
        "brand_kit_id": args.brand_kit_id,
        "edit_url": args.edit_url,
        "view_url": args.view_url,
        "source_pptx": args.pptx,
        "import_method": args.import_method,
    }
    for key, val in updates.items():
        if val is not None:
            manifest[key] = val

    if not manifest.get("brand_kit_id"):
        manifest["brand_kit_id"] = DEFAULT_BRAND_KIT_ID

    manifest["last_synced_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

    tmp_path = project_dir / ".canva_manifest.json.tmp"
    tmp_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(manifest_path)
    print(f"SUCCESS: Updated {manifest_path} (design_id={manifest.get('canva_design_id') or '<unset>'})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Canva upload & manifest helper for PM&R slides")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_up = sub.add_parser("upload", help="Upload raw file bytes to a single-use Canva upload_url")
    p_up.add_argument("--file", required=True, help="Local file path (.pptx, .png, etc.)")
    p_up.add_argument("--upload-url", default="", help="Single-use upload URL from create-upload-url")
    p_up.add_argument("--upload-url-env", default="", help="Env var holding the single-use upload URL")
    p_up.set_defaults(func=cmd_upload)

    p_bind = sub.add_parser("bind-manifest", help="Create or update canva_manifest.json in project directory")
    p_bind.add_argument("--project-dir", default=".", help="Project directory path")
    p_bind.add_argument("--design-id", default=None, help="Canva design ID (e.g. {{CANVA_DESIGN_ID}})")
    p_bind.add_argument("--folder-id", default=None, help="Canva folder ID (e.g. {{CANVA_FOLDER_ID}})")
    p_bind.add_argument("--folder-name", default=None, help="Canva folder name")
    p_bind.add_argument("--brand-kit-id", default=None, help="Canva Brand Kit ID")
    p_bind.add_argument("--edit-url", default=None, help="Canva edit URL")
    p_bind.add_argument("--view-url", default=None, help="Canva view URL")
    p_bind.add_argument("--pptx", default=None, help="Source PPTX filename")
    p_bind.add_argument("--import-method", default=None, help="Import method identifier")
    p_bind.set_defaults(func=cmd_bind_manifest)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
