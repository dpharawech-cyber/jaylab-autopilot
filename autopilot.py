#!/usr/bin/env python3
"""
autopilot.py - Scheduled autopilot for JayLab Facebook Page:
1. Streams Shopee Affiliate Global Datafeed (Preferred/Official shops, rating >= 4.85, sold >= 500).
2. Skips any itemid already recorded in data/posted_history.json and filters out sensitive items.
3. Drafts a clean JayLab Facebook post with AI worker fallback (groq-smart -> groq-fast -> openrouter-heavy).
4. Publishes photo + caption + first-comment affiliate link to Facebook Page JayLab (when --publish is passed).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import pathlib
import sys
import urllib.request
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"
HISTORY_PATH = ROOT_DIR / "data" / "posted_history.json"
LOG_DIR = ROOT_DIR / "output" / "autopilot_logs"

BLOCKED_KEYWORDS = [
    "กางเกงใน", "บ็อกเซอร์", "ยกทรง", "ชุดชั้นใน", "ถุงยาง", "เจลหล่อลื่น", "18+",
    "ยาเสพติด", "บุหรี่", "พอต", "น้ำยาบุหรี่", "เครื่องดื่มแอลกอฮอล์",
    "ขนมแมว", "อาหารแมว", "อาหารหมา", "ถุงเท้า", "สติ๊กเกอร์", "อะไหล่มอเตอร์ไซค์",
]

PREFERRED_NICHE_KEYWORDS = [
    "computer", "laptop", "mobile", "gadget", "electronics", "audio", "headphone",
    "stationery", "office", "home", "kitchen", "appliance", "lamp", "light",
    "stand", "charger", "powerbank", "keyboard", "mouse", "tablet", "ipad",
    "ขาตั้ง", "พัดลม", "ไฟ", "สายชาร์จ", "หูฟัง", "คีย์บอร์ด", "เมาส์", "ปากกา", "กล่องจัด",
]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402
import card_maker  # noqa: E402
import fb_poster  # noqa: E402
import feed_picker  # noqa: E402
import post_shopee  # noqa: E402
import reel_maker  # noqa: E402


def load_history() -> dict[str, Any]:
    if HISTORY_PATH.is_file():
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8-sig"))
    return {"posted_itemids": [], "history": []}


def save_history(data: dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def is_brand_safe(title: str, category: str) -> bool:
    text = f"{title} {category}".lower()
    return not any(kw in text for kw in BLOCKED_KEYWORDS)


def pick_next_product(
    feed_url: str,
    affiliate_id: str,
    posted_ids: set[str],
    max_mb: int = 120,
) -> dict[str, Any]:
    """Stream feed and select the top-scoring unposted Official/Preferred product."""
    req = urllib.request.Request(feed_url, headers={"User-Agent": "Mozilla/5.0"})
    max_bytes = max_mb * 1024 * 1024 if max_mb > 0 else 0
    candidates: list[dict[str, Any]] = []
    bytes_approx = 0

    with urllib.request.urlopen(req, timeout=120) as resp:
        stream = io.TextIOWrapper(resp, encoding="utf-8-sig", errors="replace", newline="")
        reader = csv.DictReader(stream)
        for row in reader:
            bytes_approx += sum(len(str(v)) for v in row.values() if v) + 50
            if max_bytes and bytes_approx > max_bytes:
                break
            itemid = (row.get("itemid") or "").strip()
            if not itemid or itemid in posted_ids:
                continue
            scored = feed_picker.score_product(
                row,
                min_price=99.0,
                max_price=890.0,
                min_sold=500,
                min_rating=4.85,
            )
            if scored is None:
                continue
            if scored["shop_type"] not in ("Official", "Preferred"):
                continue
            if not is_brand_safe(scored["title"], scored["category"]):
                continue
            niche_text = f"{scored['title']} {scored['category']}".lower()
            if any(k in niche_text for k in PREFERRED_NICHE_KEYWORDS):
                scored["score"] = round(scored["score"] * 1.45, 4)
            scored["affiliate_link"] = feed_picker.build_affiliate_link(scored["product_link"], affiliate_id)
            candidates.append(scored)
            if len(candidates) > 400:
                candidates.sort(key=lambda x: x["score"], reverse=True)
                candidates = candidates[:100]

    if not candidates:
        raise RuntimeError("No eligible unposted products found in scanned feed slice.")
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:10]


def pick_best_with_claude(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Use Claude (if ANTHROPIC_API_KEY is set) as Editor-in-Chief to pick 1 of top 10."""
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip() or len(candidates) <= 1:
        return candidates[0]

    subai_cfg = subai.load_config(post_shopee.SUBAI_DIR / "workers.json")
    summary_lines = []
    for idx, c in enumerate(candidates):
        summary_lines.append(
            f"[{idx}] {c['title'][:90]} | หมวด: {c['category']} | "
            f"ราคา {c['sale_price']:.0f}บ. (ลด {c['discount_percentage']}%) | "
            f"ขายแล้ว {c['item_sold']:,} | ★{c['item_rating']} | ร้าน {c['shop_type']} ({c['shop_name']})"
        )
    prompt = (
        "คุณคือบรรณาธิการเพจ JayLab ('ห้องทดลองคัดของดี วิเคราะห์สเปก & รีวิวก่อนป้ายยา')\n"
        "จากสินค้าขายดี 10 ตัวเลือกนี้ จงเลือกเพียง **1 ชิ้น** ที่:\n"
        "1) ตรงจริตคนไทยและภาพลักษณ์เพจ JayLab ที่สุด (Gadget, อุปกรณ์คอม/เรียน, ของใช้บ้าน/หอพักอัจฉริยะ ที่ดูมีเหตุผลในการรีวิว)\n"
        "2) มีแนวโน้มคนหยุดอ่านและกดซื้อผ่านคอมเมนต์สูงสุด\n\n"
        + "\n".join(summary_lines)
        + '\n\nตอบกลับเป็น JSON object เท่านั้น: {"index": 0, "reason": "เหตุผลสั้นๆ"}'
    )
    for worker in ["claude-fast", "claude-copywriter"]:
        try:
            res = subai.run_worker_task(subai_cfg, worker_name=worker, prompt=prompt, max_tokens=200)
            raw = res["content"].strip()
            import re
            m = re.search(r"\{[\s\S]*\}", raw)
            if m:
                data = json.loads(m.group(0))
                idx = int(data.get("index", 0))
                if 0 <= idx < len(candidates):
                    chosen = candidates[idx]
                    chosen["editor_reason"] = str(data.get("reason", ""))
                    return chosen
        except Exception:  # noqa: BLE001
            continue
    return candidates[0]


def draft_with_fallback(item: dict[str, Any], style: str) -> dict[str, Any]:
    """Draft Facebook post trying preferred workers in order, then render Deal Card image."""
    price_str = (
        f"{item['sale_price']:.0f} บาท (ลด {item['discount_percentage']}% จาก {item['price']:.0f} บาท)"
        if item.get("discount_percentage")
        else f"{item['sale_price']:.0f} บาท"
    )
    note_str = (
        f"หมวด {item['category']} | ยอดขายแล้ว {item['item_sold']:,} ชิ้น | "
        f"คะแนนรีวิว {item['item_rating']}/5 ({item['shop_type']} shop: {item['shop_name']}) | "
        f"รายละเอียด: {item.get('description', '')[:250]}"
    )
    last_err: Exception | None = None
    img_urls = item.get("images") or [item["image_link"]]
    for worker in ["claude-copywriter", "claude-fast", "groq-smart", "groq-fast", "openrouter-heavy", "glm-writer"]:
        try:
            draft = post_shopee.draft_fb_post(
                url=item["affiliate_link"],
                title=item["title"],
                price=price_str,
                note=note_str,
                link_mode="comment",
                worker_name=worker,
                style=style,
                image_urls=img_urls,
            )
            card_path = ROOT_DIR / "output" / "cards" / f"{item['itemid']}.png"
            rendered = card_maker.render_deal_card(
                item,
                draft.get("card_headline", ""),
                card_path,
                badge_text=draft.get("card_badge", ""),
            )
            draft["image"] = str(rendered) if rendered else item["image_link"]
            draft["card_rendered"] = bool(rendered)
            return draft
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    raise RuntimeError(f"All AI workers failed: {last_err}")


def main() -> int:
    subai.load_dotenv(ROOT_DIR / ".env")
    subai.load_dotenv(ROOT_DIR.parent / "ai-team-cli" / ".env")
    parser = argparse.ArgumentParser(prog="autopilot", description="JayLab scheduled affiliate autopilot")
    parser.add_argument("--max-mb", type=int, default=120, help="MB to stream from Shopee Datafeed")
    parser.add_argument("--publish", action="store_true", help="Actually publish to JayLab Facebook Page")
    parser.add_argument("--dry-run", action="store_true", help="Draft only without publishing or recording history")
    parser.add_argument("--cooldown-hours", type=float, default=5.0, help="Skip publish if last post was within N hours")
    parser.add_argument("--force", action="store_true", help="Bypass cooldown check")
    parser.add_argument("--mode", choices=["auto", "photo", "reel"], default="photo", help="auto=photo at 11:30 & reel at 19:30 ICT")
    args = parser.parse_args()

    aff_id = os.environ.get("SHOPEE_AFFILIATE_ID", "").strip()
    if not aff_id:
        raise RuntimeError("Missing SHOPEE_AFFILIATE_ID in .env")
    feed_url = os.environ.get("SHOPEE_DATAFEED_URL", feed_picker.DEFAULT_FEED_URL).strip()

    history = load_history()
    if args.publish and not args.dry_run and not args.force and args.cooldown_hours > 0:
        hist_entries = history.get("history", [])
        if hist_entries:
            last_ts_raw = hist_entries[-1].get("posted_at", "")
            if last_ts_raw:
                try:
                    last_ts = dt.datetime.fromisoformat(last_ts_raw)
                    now_ts = dt.datetime.now(last_ts.tzinfo or dt.timezone.utc)
                    elapsed_hrs = (now_ts - last_ts).total_seconds() / 3600.0
                    if elapsed_hrs < args.cooldown_hours:
                        print(
                            f"Cooldown active: last post was {elapsed_hrs:.2f}h ago (< {args.cooldown_hours}h). "
                            "Skipping duplicate publish."
                        )
                        return 0
                except ValueError:
                    pass
    posted_ids = set(history.get("posted_itemids", []))

    print(f"[1/3] Scanning Shopee feed (up to {args.max_mb} MB), skipping {len(posted_ids)} posted items...")
    top_candidates = pick_next_product(feed_url, aff_id, posted_ids, max_mb=args.max_mb)
    item = pick_best_with_claude(top_candidates)
    if item.get("editor_reason"):
        print(f"Claude Editor Pick: {item['editor_reason']}")
    print(f"Selected: [{item['sale_price']:.0f} THB | sold={item['item_sold']:,} | ★{item['item_rating']} | {item['shop_type']}] {item['title']}")

    styles = list(post_shopee.COPY_STYLES.keys())
    style = styles[len(history.get("history", [])) % len(styles)]

    bkk_hour = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=7)).hour
    target_mode = ("reel" if bkk_hour >= 17 else "photo") if args.mode == "auto" else args.mode

    print(f"[2/3] Drafting JayLab Facebook post (style={style}, mode={target_mode})...")
    draft = draft_with_fallback(item, style=style)

    reel_info = None
    if target_mode == "reel":
        try:
            mp4_path = ROOT_DIR / "output" / "reels" / f"{item['itemid']}.mp4"
            reel_info = reel_maker.render_reel_video(item, mp4_path)
            draft["reel"] = reel_info
            print(f"Rendered 9:16 Reel ({reel_info['duration_sec']}s): {mp4_path}")
        except Exception as exc:  # noqa: BLE001
            print(f"Reel render failed ({exc}); falling back to Deal Card photo.", file=sys.stderr)
            target_mode = "photo"

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"{stamp}_{item['itemid']}.json"

    if args.publish and not args.dry_run:
        print(f"[3/3] Publishing ({target_mode}) to JayLab Facebook Page...")
        if target_mode == "reel" and reel_info:
            try:
                pub = fb_poster.publish_reel_to_page(
                    video_path=reel_info["mp4_path"],
                    description=draft["caption"],
                    first_comment=draft["first_comment"],
                )
            except Exception as exc:  # noqa: BLE001
                print(f"Reel upload failed ({exc}); falling back to Deal Card photo.", file=sys.stderr)
                pub = fb_poster.publish_to_page(
                    message=draft["caption"],
                    image=draft["image"],
                    first_comment=draft["first_comment"],
                )
        else:
            pub = fb_poster.publish_to_page(
                message=draft["caption"],
                image=draft["image"],
                first_comment=draft["first_comment"],
            )
        draft["published"] = pub
        history.setdefault("posted_itemids", []).append(item["itemid"])
        history.setdefault("history", []).append({
            "itemid": item["itemid"],
            "title": item["title"],
            "mode": target_mode,
            "post_id": pub.get("post_id", ""),
            "post_url": pub.get("post_url", ""),
            "posted_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        })
        save_history(history)
        print(f"PUBLISHED: {pub.get('post_url')}")
    else:
        print("[3/3] Dry-run complete (not published).")

    log_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Log saved: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
