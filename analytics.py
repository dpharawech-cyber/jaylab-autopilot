#!/usr/bin/env python3
"""
analytics.py - Fetch recent JayLab Facebook Page post performance (likes, comments, shares)
and save a structured report to help identify which products and copy styles convert best.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
REPORT_PATH = ROOT_DIR / "output" / "analytics_report.json"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(ROOT_DIR))
import fb_poster  # type: ignore  # noqa: E402


def fetch_page_analytics(limit: int = 20) -> list[dict[str, Any]]:
    """Query Meta Graph API for recent Page posts with engagement summaries."""
    page_id, token = fb_poster.get_fb_credentials()
    res = fb_poster.graph_request(
        f"{page_id}/posts",
        {
            "fields": "id,created_time,message,shares,likes.summary(true),comments.summary(true)",
            "limit": limit,
            "access_token": token,
        },
        method="GET",
    )
    rows: list[dict[str, Any]] = []
    for p in res.get("data", []):
        msg = (p.get("message") or "").strip()
        if not msg:
            continue
        likes = int(p.get("likes", {}).get("summary", {}).get("total_count", 0))
        comments = int(p.get("comments", {}).get("summary", {}).get("total_count", 0))
        shares = int(p.get("shares", {}).get("count", 0))
        eng_score = likes + comments * 2 + shares * 3
        rows.append({
            "post_id": p["id"],
            "created_time": p.get("created_time", ""),
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "engagement_score": eng_score,
            "preview": msg.splitlines()[0][:80],
            "post_url": f"https://www.facebook.com/{p['id']}",
        })
    rows.sort(key=lambda x: x["engagement_score"], reverse=True)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(prog="analytics", description="JayLab Facebook Page post analytics")
    parser.add_argument("--limit", type=int, default=20, help="Number of recent posts to inspect")
    args = parser.parse_args()

    rows = fetch_page_analytics(limit=args.limit)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"JayLab Engagement Report ({len(rows)} posts):")
    for idx, r in enumerate(rows, 1):
        print(
            f"{idx:2d}. [score={r['engagement_score']:3d} | 👍{r['likes']} 💬{r['comments']} 🔁{r['shares']}] "
            f"{r['created_time'][:10]} | {r['preview']}"
        )
    print(f"\nSaved JSON report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
