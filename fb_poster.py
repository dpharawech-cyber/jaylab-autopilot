#!/usr/bin/env python3
"""
fb_poster.py - Publish posts, photos, and first-comment affiliate links to a Facebook Page
using the official Meta Graph API (Python stdlib only).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"
DOTENV_PATH = ROOT_DIR / ".env"
GRAPH_VERSION = "v21.0"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402


def get_fb_credentials() -> tuple[str, str]:
    """Load FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN from .env or environment."""
    subai.load_dotenv(DOTENV_PATH)
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if not page_id or not token:
        raise RuntimeError(
            "Missing FB_PAGE_ID or FB_PAGE_ACCESS_TOKEN. "
            f"Add them to {DOTENV_PATH} (see README_FB_SETUP.md)."
        )
    return page_id, token


def graph_request(
    endpoint: str,
    params: dict[str, Any] | None = None,
    method: str = "GET",
    file_field: tuple[str, pathlib.Path] | None = None,
) -> dict[str, Any]:
    """Call Meta Graph API with URL-encoded form or multipart file upload."""
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{endpoint.lstrip('/')}"
    params = params or {}

    if method == "GET":
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, method="GET")
    elif file_field is not None:
        boundary = uuid.uuid4().hex
        field_name, file_path = file_field
        mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        parts: list[bytes] = []
        for k, v in params.items():
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
            )
        file_bytes = file_path.read_bytes()
        parts.append(
            (
                f"--{boundary}\r\n"
                f"Content-Disposition: form-data; name=\"{field_name}\"; filename=\"{file_path.name}\"\r\n"
                f"Content-Type: {mime_type}\r\n\r\n"
            ).encode("utf-8")
            + file_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
    else:
        body = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(url, data=body, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Facebook Graph API HTTP {exc.code}: {err_body}") from exc


def verify_page() -> dict[str, Any]:
    """Verify FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN without publishing."""
    page_id, token = get_fb_credentials()
    return graph_request(page_id, {"fields": "id,name,link", "access_token": token}, method="GET")


def publish_to_page(
    message: str,
    image: str | None = None,
    first_comment: str | None = None,
) -> dict[str, Any]:
    """Publish a text or photo post to the Facebook Page, plus optional first comment."""
    page_id, token = get_fb_credentials()

    if image:
        img_path = pathlib.Path(image)
        if img_path.is_file():
            res = graph_request(
                f"{page_id}/photos",
                params={"caption": message, "access_token": token},
                method="POST",
                file_field=("source", img_path),
            )
        else:
            res = graph_request(
                f"{page_id}/photos",
                params={"caption": message, "url": image, "access_token": token},
                method="POST",
            )
        post_id = res.get("post_id") or res.get("id", "")
    else:
        res = graph_request(
            f"{page_id}/feed",
            params={"message": message, "access_token": token},
            method="POST",
        )
        post_id = res.get("id", "")

    comment_res = None
    if first_comment and post_id:
        comment_res = graph_request(
            f"{post_id}/comments",
            params={"message": first_comment, "access_token": token},
            method="POST",
        )

    return {
        "post_id": post_id,
        "photo_id": res.get("id") if image else None,
        "comment_id": comment_res.get("id") if comment_res else None,
        "post_url": f"https://www.facebook.com/{post_id}" if post_id else "",
    }


def publish_reel_to_page(
    video_path: str | pathlib.Path,
    description: str,
    first_comment: str | None = None,
) -> dict[str, Any]:
    """Publish a 9:16 MP4 Reel to the Facebook Page via Meta Graph API 3-phase upload."""
    page_id, token = get_fb_credentials()
    vp = pathlib.Path(video_path)
    if not vp.is_file():
        raise FileNotFoundError(f"Reel video not found: {vp}")

    # Phase 1: Start upload session
    start_res = graph_request(
        f"{page_id}/video_reels",
        params={"upload_phase": "start", "access_token": token},
        method="POST",
    )
    video_id = start_res.get("video_id", "")
    upload_url = start_res.get("upload_url", "")
    if not video_id or not upload_url:
        raise RuntimeError(f"Failed to start Reel upload: {start_res}")

    # Phase 2: Upload raw MP4 binary
    video_bytes = vp.read_bytes()
    req = urllib.request.Request(
        upload_url,
        data=video_bytes,
        headers={
            "Authorization": f"OAuth {token}",
            "offset": "0",
            "file_size": str(len(video_bytes)),
            "Content-Type": "application/octet-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            upload_res = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Reel binary upload HTTP {exc.code}: {err_body}") from exc
    if not upload_res.get("success", True):
        raise RuntimeError(f"Reel binary upload failed: {upload_res}")

    # Phase 3: Finish & publish Reel
    finish_res = graph_request(
        f"{page_id}/video_reels",
        params={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": description,
            "access_token": token,
        },
        method="POST",
    )

    comment_res = None
    if first_comment and video_id:
        try:
            comment_res = graph_request(
                f"{video_id}/comments",
                params={"message": first_comment, "access_token": token},
                method="POST",
            )
        except Exception:  # noqa: BLE001
            comment_res = None

    return {
        "post_id": video_id,
        "video_id": video_id,
        "finish": finish_res,
        "comment_id": comment_res.get("id") if comment_res else None,
        "post_url": f"https://www.facebook.com/reel/{video_id}" if video_id else "",
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="fb_poster", description="Facebook Page Graph API poster")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("verify", help="Verify Facebook Page token and page name")

    p_post = sub.add_parser("post", help="Publish a post to Facebook Page")
    p_post.add_argument("-m", "--message", help="Post caption text")
    p_post.add_argument("-f", "--file", help="Read post caption from file")
    p_post.add_argument("-i", "--image", help="Optional local image path or public image URL")
    p_post.add_argument("-c", "--comment", help="Optional first comment (e.g. affiliate link)")

    args = parser.parse_args()
    try:
        if args.command == "verify":
            info = verify_page()
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        msg = pathlib.Path(args.file).read_text(encoding="utf-8-sig") if args.file else (args.message or "")
        if not msg.strip():
            print("Provide --message or --file.", file=sys.stderr)
            return 1
        out = publish_to_page(msg, image=args.image, first_comment=args.comment)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
