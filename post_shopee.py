#!/usr/bin/env python3
"""
post_shopee.py - Turn a Shopee product link (+ optional title/price/image) into a
ready-to-publish Facebook Page post with AI copywriting and automatic first-comment
affiliate link injection.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"
CONFIG_PATH = ROOT_DIR / "config.json"
OUTPUT_DIR = ROOT_DIR / "output"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402
import card_maker  # noqa: E402
import fb_poster  # noqa: E402
import feed_picker  # noqa: E402

COPY_STYLES: dict[str, str] = {
    "lab_review": (
        "สไตล์ 'ห้องทดลองสรุปให้' (เหมือนคนลองเทียบข้อมูลจริงแล้วเล่าให้เพื่อนฟัง):\n"
        "- เปิดด้วย 1 ประโยคที่สะดุดใจ เช่น ตั้งคำถามกับตัวเลขยอดขายหรือราคาโปร\n"
        "- สรุปเป็นย่อหน้าสั้นๆ 2-3 ย่อหน้า (ห้ามใช้รายการ ✅ ซ้ำๆ เกิน 2 ข้อ) เล่าทั้ง 'จุดที่คุ้มจริง' และแทรก 'ข้อสังเกต/เหมาะกับใคร' 1 ข้อแบบตรงไปตรงมาเพื่อให้คนเชื่อถือ\n"
        "- อ่านง่าย เหมือนคนพิมพ์เล่าเองบน Facebook"
    ),
    "deal_alert": (
        "สไตล์ 'แจ้งพิกัดดีลคุ้มแบบกระชับ' (สั้น อ่านจบใน 5 วินาที):\n"
        "- เปิดด้วยตัวเลขราคาเต็มเทียบราคาลด หรือจุดเด่นที่ทำให้คนซื้อซ้ำเยอะ\n"
        "- เล่าเหตุผลสั้นๆ แค่ 3-4 บรรทัด (ห้ามยาว ห้ามเยิ่นเย้อ)\n"
        "- น้ำเสียงจริงใจ ไม่ใช้คำโฆษณาเวอร์อย่าง 'ระดับพรีเมียม' หรือ 'ห้ามพลาดเด็ดขาด'"
    ),
    "pain_point_story": (
        "สไตล์ 'เล่าจากปัญหาใกล้ตัว':\n"
        "- เปิดด้วยสถานการณ์น่าหงุดหงิดที่คนเจอบ่อยในชีวิตประจำวัน 1-2 บรรทัด\n"
        "- เล่าว่าไอเทมนี้ช่วยแก้ตรงจุดนั้นยังไงโดยอ้างอิงเฉพาะข้อมูลที่มีจริง\n"
        "- ใส่เหตุผลว่าทำไมตัวนี้ถึงน่ากด (คะแนนรีวิว / ยอดขาย / ร้าน Official หรือร้านแนะนำ)"
    ),
}


def try_fetch_og_metadata(url: str) -> dict[str, str]:
    """Best-effort OpenGraph fetch; returns empty fields if blocked or login-walled."""
    info = {"resolved_url": url, "title": "", "description": "", "image": ""}
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "th-TH,th;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            info["resolved_url"] = resp.geturl()
            raw = resp.read(250_000).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        raw = ""

    for prop, key in [("og:title", "title"), ("og:description", "description"), ("og:image", "image")]:
        m = re.search(
            rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']+)["\']',
            raw,
            flags=re.IGNORECASE,
        )
        if m:
            val = html.unescape(m.group(1)).strip()
            # Ignore generic Shopee login wall titles
            if key == "title" and any(x in val.lower() for x in ["login", "เข้าสู่ระบบ", "shopee thailand |"]):
                continue
            info[key] = val

    if not info["title"]:
        parsed = urllib.parse.urlparse(info["resolved_url"])
        slug = urllib.parse.unquote(parsed.path.strip("/").split("/")[0] if parsed.path else "")
        if slug and "-i." in slug:
            info["title"] = slug.split("-i.")[0].replace("-", " ").strip()
    return info


def draft_fb_post(
    url: str,
    title: str,
    price: str | None,
    note: str | None,
    link_mode: str,
    worker_name: str | None,
    style: str = "lab_review",
) -> dict[str, Any]:
    """Generate a natural Facebook Page post draft, Deal Card headline, and first-comment text."""
    subai.load_dotenv(ROOT_DIR / ".env")
    subai.load_dotenv(ROOT_DIR.parent / "ai-team-cli" / ".env")
    subai_cfg = subai.load_config(SUBAI_DIR / "workers.json")
    app_cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))

    worker = worker_name or app_cfg["workers"]["social_post"]
    style_guide = COPY_STYLES.get(style, COPY_STYLES["lab_review"])
    cta_instruction = (
        "ปิดท้ายอย่างเป็นธรรมชาติชวนไปเช็กโปร/กดพิกัดในคอมเมนต์แรก (เช่น 'แปะพิกัดร้านแท้ไว้ให้ในคอมเมนต์แรก เผื่อใครอยากลองกดเช็กโค้ดลดเพิ่มครับ 👇') ห้ามใส่ URL ในแคปชัน"
        if link_mode == "comment"
        else "ปิดด้วย CTA ชวนเช็กโปรพร้อมวาง {{AFFILIATE_LINK}} ไว้ 1 จุด"
    )

    prompt = (
        f"โทนเสียงแบรนด์: {app_cfg['brand_voice']}\n"
        f"สินค้า Shopee: {title}\n"
        f"ราคาอ้างอิง: {price or 'ไม่ระบุ'}\n"
        f"ข้อมูลสินค้า: {note or 'เน้นความคุ้มค่า ใช้งานได้จริง รีวิวดี'}\n\n"
        f"รูปแบบการเขียนรอบนี้:\n{style_guide}\n\n"
        "ข้อบังคับสำคัญ:\n"
        "1. บรรทัดแรกสุดให้ขึ้นต้นด้วย `CARD_HEADLINE: ` ตามด้วยพาดหัวสั้นๆ 4-7 คำสำหรับใส่บนรูปโปรโมท (อ่านปุ๊บรู้เลยว่าคืออะไรและคุ้มยังไง)\n"
        "2. ตั้งแต่บรรทัดที่ 2 เป็นต้นไปให้เขียนตัวแคปชัน Facebook จริง\n"
        "3. ห้ามใส่คำกำกับโครงสร้างอย่าง 'Hook:', 'ปัญหา:', 'Soft CTA:' และห้ามแต่งตัวเลขสเปกที่ไม่ปรากฏในข้อมูล\n"
        "4. ห้ามอ้างว่าสินค้าเป็นของแบรนด์ JayLab (ให้เขียนในฐานะผู้คัดเลือก/แนะนำสินค้าเท่านั้น) และห้ามเปลี่ยนประเภทของร้าน (เช่น Preferred shop ห้ามเขียนเป็น Official shop)\n"
        f"5. {cta_instruction}\n"
        "6. ปิดท้ายด้วยแฮชแท็ก 3-4 คำพอ"
    )

    res = subai.run_worker_task(subai_cfg, worker_name=worker, prompt=prompt, temperature=0.8)
    raw = res["content"].strip()

    card_headline = title[:42]
    lines = raw.splitlines()
    if lines and lines[0].strip().upper().startswith("CARD_HEADLINE:"):
        card_headline = lines[0].split(":", 1)[1].strip().strip('"').strip("'")
        body = "\n".join(lines[1:]).strip()
    else:
        body = raw

    disclosure = app_cfg.get("disclosure_text", "")
    if link_mode == "comment":
        caption = body.replace("{{AFFILIATE_LINK}}", "").strip()
        first_comment = (
            f"พิกัดร้านแท้ Shopee เช็กราคา/เก็บโค้ดลดเพิ่มตรงนี้ได้เลยครับ 👇\n{url}\n\n({disclosure})"
        )
    else:
        if "{{AFFILIATE_LINK}}" in body:
            caption = body.replace("{{AFFILIATE_LINK}}", url)
        else:
            caption = f"{body}\n\nพิกัดสินค้า: {url}"
        if disclosure and disclosure not in caption:
            caption = f"{caption}\n\n---\n*{disclosure}*"
        first_comment = ""

    return {
        "shopee_url": url,
        "title": title,
        "style": style,
        "card_headline": card_headline,
        "link_mode": link_mode,
        "worker": worker,
        "model": res["model"],
        "caption": caption,
        "first_comment": first_comment,
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="post_shopee", description="Shopee link -> AI FB post -> Publish")
    parser.add_argument("--url", help="Shopee affiliate URL")
    parser.add_argument("--from-pick", type=int, help="Use product #N (1-based) from data/top_picks.json")
    parser.add_argument("--title", help="Product name (recommended if Shopee blocks auto-fetch)")
    parser.add_argument("--price", help="Optional price text, e.g. 590 บาท")
    parser.add_argument("--note", help="Optional extra selling points or audience note")
    parser.add_argument("--image", help="Optional local image path or public image URL")
    parser.add_argument("--link-mode", choices=["comment", "body"], default="comment", help="Put affiliate link in first comment (recommended) or post body")
    parser.add_argument("--worker", help="Override AI worker (e.g. groq-smart, glm-writer, openrouter-heavy)")
    parser.add_argument("--publish", action="store_true", help="Publish immediately to Facebook Page")
    parser.add_argument("--publish-draft", help="Publish an existing saved draft JSON file")
    args = parser.parse_args()

    try:
        if args.publish_draft:
            draft = json.loads(pathlib.Path(args.publish_draft).read_text(encoding="utf-8-sig"))
            if "REPLACE_WITH_SHOPEE_AFFILIATE_ID" in draft.get("shopee_url", ""):
                raise RuntimeError("Cannot publish: SHOPEE_AFFILIATE_ID is still missing in .env (placeholder link detected).")
            img = args.image or draft.get("image") or None
            pub = fb_poster.publish_to_page(
                message=draft["caption"],
                image=img,
                first_comment=draft.get("first_comment") or None,
            )
            draft["published"] = pub
            pathlib.Path(args.publish_draft).write_text(
                json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("PUBLISHED TO FACEBOOK PAGE:")
            print(json.dumps(pub, ensure_ascii=False, indent=2))
            return 0

        if args.from_pick is not None:
            if not feed_picker.TOP_PICKS_PATH.is_file():
                raise RuntimeError(f"Missing {feed_picker.TOP_PICKS_PATH}. Run feed_picker.py first.")
            picks_data = json.loads(feed_picker.TOP_PICKS_PATH.read_text(encoding="utf-8-sig"))
            picks = picks_data.get("top_picks", [])
            idx = args.from_pick - 1
            if idx < 0 or idx >= len(picks):
                raise RuntimeError(f"--from-pick must be between 1 and {len(picks)}")
            item = picks[idx]
            subai.load_dotenv(ROOT_DIR / ".env")
            aff_id = os.environ.get("SHOPEE_AFFILIATE_ID", "").strip()
            args.url = feed_picker.build_affiliate_link(item["product_link"], aff_id)
            args.title = args.title or item["title"]
            args.price = args.price or (
                f"{item['sale_price']:.0f} บาท (ลด {item['discount_percentage']}% จาก {item['price']:.0f} บาท)"
                if item.get("discount_percentage")
                else f"{item['sale_price']:.0f} บาท"
            )
            args.note = args.note or (
                f"หมวด {item['category']} | ยอดขายแล้ว {item['item_sold']:,} ชิ้น | "
                f"คะแนนรีวิว {item['item_rating']}/5 ({item['shop_type']} shop: {item['shop_name']}) | "
                f"รายละเอียด: {item.get('description', '')[:250]}"
            )
            args.image = args.image or item.get("image_link")

        if not args.url:
            print("Provide --url, --from-pick, or --publish-draft.", file=sys.stderr)
            return 1

        if args.publish and "REPLACE_WITH_SHOPEE_AFFILIATE_ID" in args.url:
            raise RuntimeError("Cannot publish: set SHOPEE_AFFILIATE_ID in .env before publishing.")

        og = {"title": "", "image": ""} if args.from_pick is not None else try_fetch_og_metadata(args.url)
        title = args.title or og.get("title", "")
        if not title:
            print(
                "Could not auto-read product title from Shopee link (likely login/anti-bot wall).\n"
                "Please re-run with --title \"ชื่อสินค้า\"",
                file=sys.stderr,
            )
            return 2

        image = args.image or og.get("image") or None
        draft = draft_fb_post(
            url=args.url,
            title=title,
            price=args.price,
            note=args.note,
            link_mode=args.link_mode,
            worker_name=args.worker,
        )
        draft["image"] = image or ""

        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = OUTPUT_DIR / "fb_drafts"
        out_dir.mkdir(parents=True, exist_ok=True)
        draft_path = out_dir / f"{stamp}_shopee_fb.json"

        if args.publish:
            pub = fb_poster.publish_to_page(
                message=draft["caption"],
                image=image,
                first_comment=draft.get("first_comment") or None,
            )
            draft["published"] = pub

        draft_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"Draft saved: {draft_path}")
        print("\n=== POST CAPTION ===")
        print(draft["caption"])
        if draft["first_comment"]:
            print("\n=== FIRST COMMENT (AFFILIATE LINK) ===")
            print(draft["first_comment"])
        if image:
            print(f"\nImage: {image}")
        if args.publish:
            print("\n=== PUBLISHED ===")
            print(json.dumps(draft["published"], ensure_ascii=False, indent=2))
        else:
            print(f"\nPreview only. To publish to Facebook Page, run:\n  python post_shopee.py --publish-draft \"{draft_path}\"")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
