#!/usr/bin/env python3
"""
factory.py - Automated AI Content + Affiliate Link Pipeline.
Reuses subai.py from ../ai-team-cli to orchestrate multiple free/low-cost AI workers:
1. Strategist worker brainstorms distinct content angles for a catalog item.
2. Specialist workers draft platform-specific content in parallel using {{AFFILIATE_LINK}}.
3. Deterministic link injector inserts exact affiliate URLs + disclosure and builds a review queue.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import json
import pathlib
import re
import sys
import urllib.parse
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"
CATALOG_PATH = ROOT_DIR / "catalog.json"
CONFIG_PATH = ROOT_DIR / "config.json"
OUTPUT_DIR = ROOT_DIR / "output"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

if not (SUBAI_DIR / "subai.py").is_file():
    raise RuntimeError(f"Expected subai.py at {SUBAI_DIR / 'subai.py'}")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402


FORMAT_SPECS: dict[str, dict[str, str]] = {
    "tiktok_script": {
        "worker_role": "short_script",
        "label": "TikTok / Reels Script",
        "instructions": (
            "เขียนสคริปต์คลิปสั้น TikTok/Reels (ความยาว 35-50 วินาที, ภาษาไทยเป็นธรรมชาติ) แบ่งหัวข้อชัดเจน:\n"
            "- [0-3 วิ Hook]: ประโยคหยุดนิ้วทันที\n"
            "- [3-35 วิ เนื้อหา/Visual]: เล่าปัญหา + วิธีแก้ + ภาพที่ควรถ่าย\n"
            "- [35-45 วิ Soft CTA]: ชวนดูรายละเอียดหรือกดตะกร้า/ลิงก์แบบไม่ฮาร์ดเซลล์\n"
            "- [แคปชัน + แฮชแท็ก]: แคปชันสั้นพร้อมแฮชแท็ก 4-5 คำ\n"
            "- [ข้อความปักหมุดคอมเมนต์]: ใส่ {{AFFILIATE_LINK}} ลงในข้อความปักหมุดให้เรียบร้อย"
        ),
    },
    "facebook_post": {
        "worker_role": "social_post",
        "label": "Facebook / IG Post",
        "instructions": (
            "เขียนโพสต์ Facebook/IG ภาษาไทยสไตล์เล่าเรื่องจริง (อ่านง่าย เว้นบรรทัดดี):\n"
            "- เปิดด้วย Hook 1-2 บรรทัดที่ตรงกับ Pain Point\n"
            "- เล่าคุณค่า/ข้อดีที่ช่วยแก้ปัญหาจริง (ไม่เว่อร์เกินจริง)\n"
            "- ปิดด้วย Soft CTA พร้อมแทรก {{AFFILIATE_LINK}} ไว้ 1 จุดอย่างเป็นธรรมชาติ\n"
            "- ใส่แฮชแท็ก 3-5 คำท้ายโพสต์"
        ),
    },
    "seo_article": {
        "worker_role": "strategist",
        "label": "SEO Review Article",
        "instructions": (
            "เขียนบทความรีวิว/เปรียบเทียบสั้นสไตล์ SEO (Markdown) ภาษาไทย:\n"
            "- H1 หัวข้อที่คนค้นหาบ่อย\n"
            "- สรุปเหมาะกับใคร / ไม่เหมาะกับใคร\n"
            "- ตารางเปรียบเทียบจุดเด่น-ข้อสังเกต\n"
            "- ปิดท้ายด้วย Call-to-Action พร้อม {{AFFILIATE_LINK}}"
        ),
    },
}


def load_json(path: pathlib.Path) -> Any:
    """Read UTF-8 JSON (handling optional BOM from PowerShell)."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def parse_json_array(raw_text: str) -> list[dict[str, Any]]:
    """Extract a JSON array from model output, stripping markdown code fences if present."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        bracket_match = re.search(r"(\[[\s\S]*\])", cleaned)
        if bracket_match:
            cleaned = bracket_match.group(1)
    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Expected JSON array of angles")
    return data


def build_tracked_url(product: dict[str, Any], fmt: str, angle_idx: int) -> str:
    """Return exact affiliate URL, appending UTM tags only when explicitly enabled."""
    base_url = product["affiliate_url"].strip()
    if not product.get("append_utm", False):
        return base_url
    parsed = urllib.parse.urlparse(base_url)
    params = dict(urllib.parse.parse_qsl(parsed.query))
    params.update({
        "utm_source": fmt,
        "utm_medium": "affiliate_ai",
        "utm_campaign": f"{product['id']}_a{angle_idx}",
    })
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(params)))


def inject_link_and_disclosure(text: str, tracked_url: str, disclosure: str) -> str:
    """Deterministically substitute {{AFFILIATE_LINK}} and append disclosure once."""
    if "{{AFFILIATE_LINK}}" in text:
        result = text.replace("{{AFFILIATE_LINK}}", tracked_url)
    else:
        result = f"{text.rstrip()}\n\nพิกัดสินค้า: {tracked_url}"
    if disclosure and disclosure not in result:
        result = f"{result.rstrip()}\n\n---\n*{disclosure}*"
    return result


def generate_angles(
    subai_cfg: dict[str, Any],
    app_cfg: dict[str, Any],
    product: dict[str, Any],
    num_angles: int,
) -> list[dict[str, Any]]:
    """Use strategist worker to plan distinct content angles."""
    worker = app_cfg["workers"]["strategist"]
    prompt = (
        f"แบรนด์โทน: {app_cfg['brand_voice']}\n"
        f"สินค้า: {product['name']} (ราคา {product.get('price_thb', '-')} บาท)\n"
        f"กลุ่มเป้าหมาย: {product.get('target_audience', '')}\n"
        f"ปัญหาของลูกค้า: {', '.join(product.get('pain_points', []))}\n"
        f"จุดเด่น: {', '.join(product.get('key_benefits', []))}\n\n"
        f"จงคิดมุมคอนเทนต์ (Content Angles) ที่แตกต่างกันและไม่ซ้ำซากจำนวน {num_angles} มุม\n"
        'ตอบกลับเป็น JSON array เท่านั้น รูปแบบ: [{"angle_title": "...", "hook_idea": "...", "focus": "..."}]'
    )
    res = subai.run_worker_task(subai_cfg, worker_name=worker, prompt=prompt, temperature=0.7)
    try:
        angles = parse_json_array(res["content"])
        return angles[:num_angles]
    except Exception:  # noqa: BLE001
        return [
            {
                "angle_title": f"มุมแก้ปัญหา #{i + 1}: {product['name']}",
                "hook_idea": (product.get("pain_points") or ["ปัญหาที่เจอบ่อย"])[i % max(1, len(product.get("pain_points", [])))],
                "focus": ", ".join(product.get("key_benefits", [])),
            }
            for i in range(num_angles)
        ]


def produce_piece(
    subai_cfg: dict[str, Any],
    app_cfg: dict[str, Any],
    product: dict[str, Any],
    angle: dict[str, Any],
    angle_idx: int,
    fmt: str,
) -> dict[str, Any]:
    """Generate one formatted piece of content and inject exact affiliate URL."""
    spec = FORMAT_SPECS[fmt]
    worker = app_cfg["workers"][spec["worker_role"]]
    prompt = (
        f"โทนเสียงแบรนด์: {app_cfg['brand_voice']}\n"
        f"สินค้า: {product['name']} (ราคา {product.get('price_thb', '-')} บาท)\n"
        f"กลุ่มเป้าหมาย: {product.get('target_audience', '')}\n"
        f"จุดเด่น: {', '.join(product.get('key_benefits', []))}\n"
        f"มุมคอนเทนต์: {angle.get('angle_title', '')}\n"
        f"ไอเดีย Hook: {angle.get('hook_idea', '')}\n"
        f"แก่นเรื่อง: {angle.get('focus', '')}\n\n"
        f"คำสั่งรูปแบบ ({spec['label']}):\n{spec['instructions']}\n\n"
        "ข้อบังคับสำคัญ: ห้ามคิดลิงก์ URL ขึ้นมาเอง ให้ใช้คำว่า {{AFFILIATE_LINK}} ตรงตำแหน่งที่จะวางลิงก์เท่านั้น"
    )
    res = subai.run_worker_task(subai_cfg, worker_name=worker, prompt=prompt, temperature=0.75)
    tracked_url = build_tracked_url(product, fmt, angle_idx)
    final_body = inject_link_and_disclosure(res["content"], tracked_url, app_cfg.get("disclosure_text", ""))
    return {
        "angle_index": angle_idx,
        "angle_title": angle.get("angle_title", ""),
        "format": fmt,
        "worker": worker,
        "model": res["model"],
        "affiliate_url": tracked_url,
        "status": "pending_review",
        "content": final_body,
    }


def cmd_list(_args: argparse.Namespace) -> int:
    """List products in catalog.json."""
    catalog = load_json(CATALOG_PATH)
    print("Affiliate Product Catalog:")
    for item in catalog:
        print(f"  - {item['id']:20s} | {item.get('price_thb', '-')} THB | {item['name']}")
        print(f"    Link: {item['affiliate_url']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Run full ideation + parallel content production + link injection pipeline."""
    subai.load_dotenv(ROOT_DIR / ".env")
    subai.load_dotenv(ROOT_DIR.parent / "ai-team-cli" / ".env")
    subai_cfg = subai.load_config(SUBAI_DIR / "workers.json")
    app_cfg = load_json(CONFIG_PATH)
    catalog = load_json(CATALOG_PATH)

    product = next((p for p in catalog if p["id"] == args.product), None)
    if not product:
        ids = ", ".join(p["id"] for p in catalog)
        print(f"Unknown product '{args.product}'. Available: {ids}", file=sys.stderr)
        return 1

    formats = args.formats or app_cfg["default_formats"]
    for f in formats:
        if f not in FORMAT_SPECS:
            print(f"Unknown format '{f}'. Choices: {', '.join(FORMAT_SPECS)}", file=sys.stderr)
            return 1

    print(f"[1/3] Brainstorming {args.angles} content angles via '{app_cfg['workers']['strategist']}'...")
    angles = generate_angles(subai_cfg, app_cfg, product, args.angles)

    jobs = [(idx + 1, angle, fmt) for idx, angle in enumerate(angles) for fmt in formats]
    print(f"[2/3] Producing {len(jobs)} content pieces in parallel...")
    pieces: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futs = [
            pool.submit(produce_piece, subai_cfg, app_cfg, product, angle, a_idx, fmt)
            for a_idx, angle, fmt in jobs
        ]
        for fut in concurrent.futures.as_completed(futs):
            pieces.append(fut.result())

    pieces.sort(key=lambda x: (x["angle_index"], x["format"]))

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    batch_dir = OUTPUT_DIR / f"{stamp}_{product['id']}"
    batch_dir.mkdir(parents=True, exist_ok=True)

    queue_rows = []
    for p in pieces:
        filename = f"angle{p['angle_index']}_{p['format']}.md"
        file_path = batch_dir / filename
        header = (
            f"<!-- product: {product['id']} | format: {p['format']} | worker: {p['worker']} ({p['model']}) | status: {p['status']} -->\n\n"
        )
        file_path.write_text(header + p["content"], encoding="utf-8")
        queue_rows.append({
            "file": filename,
            "product_id": product["id"],
            "angle_index": p["angle_index"],
            "angle_title": p["angle_title"],
            "format": p["format"],
            "worker": p["worker"],
            "model": p["model"],
            "affiliate_url": p["affiliate_url"],
            "status": p["status"],
        })

    (batch_dir / "queue.json").write_text(json.dumps(queue_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    with (batch_dir / "queue.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(queue_rows[0].keys()))
        writer.writeheader()
        writer.writerows(queue_rows)

    print(f"[3/3] Done! Generated {len(pieces)} pieces in: {batch_dir}")
    for row in queue_rows:
        print(f"  - {row['file']} ({row['worker']} -> {row['model']}) | {row['angle_title']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="factory", description="AI Content + Affiliate Factory")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List products in catalog.json")
    p_list.set_defaults(func=cmd_list)

    p_run = sub.add_parser("run", help="Generate content batch with affiliate links")
    p_run.add_argument("-p", "--product", required=True, help="Product ID from catalog.json")
    p_run.add_argument("-a", "--angles", type=int, default=2, help="Number of content angles")
    p_run.add_argument("-f", "--formats", nargs="+", help="Formats: tiktok_script facebook_post seo_article")
    p_run.add_argument("-c", "--concurrency", type=int, default=4)
    p_run.set_defaults(func=cmd_run)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
