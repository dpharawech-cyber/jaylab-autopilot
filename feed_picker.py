#!/usr/bin/env python3
"""
feed_picker.py - Stream the Shopee Affiliate Global Product Datafeed without saving
4+ GB to disk, filter for affordable + best-selling + high-rated items, and save
a compact top_picks.json for JayLab affiliate posting.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import pathlib
import sys
import urllib.parse
import urllib.request
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"
DOTENV_PATH = ROOT_DIR / ".env"
DATA_DIR = ROOT_DIR / "data"
TOP_PICKS_PATH = DATA_DIR / "top_picks.json"

DEFAULT_FEED_URL = (
    "https://affiliate.shopee.co.th/api/v1/datafeed/download"
    "?id=YWJjZGVmZ2hpamtsbW5vcHBN5NpCWc_cJAzlYyIJ5ucFaO3p-Cmchoc8YmumCd5T"
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402


def parse_float(val: str, default: float = 0.0) -> float:
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:  # noqa: BLE001
        return default


def parse_int(val: str, default: int = 0) -> int:
    try:
        return int(float(str(val).replace(",", "").strip()))
    except Exception:  # noqa: BLE001
        return default


def build_affiliate_link(product_link: str, affiliate_id: str, sub_id: str = "jaylab") -> str:
    """Build Shopee Affiliate an_redir link with affiliate_id and sub_id."""
    encoded = urllib.parse.quote(product_link.strip(), safe="")
    aff = affiliate_id.strip() or "REPLACE_WITH_SHOPEE_AFFILIATE_ID"
    return f"https://s.shopee.co.th/an_redir?origin_link={encoded}&affiliate_id={aff}&sub_id={urllib.parse.quote(sub_id)}"


def score_product(row: dict[str, str], min_price: float, max_price: float, min_sold: int, min_rating: float) -> dict[str, Any] | None:
    """Filter and score a single CSV row for cheap + popular + trustworthy quality."""
    if row.get("holiday_mode_on") == "On":
        return None
    stock = parse_int(row.get("stock", "0"))
    sold = parse_int(row.get("item_sold", "0"))
    rating = parse_float(row.get("item_rating", "0"))
    sale_price = parse_float(row.get("sale_price") or row.get("price") or "0")
    orig_price = parse_float(row.get("price") or "0")
    discount = parse_int(row.get("discount_percentage", "0"))

    if stock <= 0 or sold < min_sold or rating < min_rating:
        return None
    if sale_price < min_price or sale_price > max_price:
        return None

    title = (row.get("title") or "").strip()
    product_link = (row.get("product_link") or "").strip()
    image_link = (row.get("image_link") or "").strip()
    if not title or not product_link or not image_link:
        return None

    extra_images = [image_link]
    for col in ("additional_image_link", "image_link_3", "image_link_4", "image_link_5", "image_link_6"):
        val = (row.get(col) or "").strip()
        if val and val not in extra_images:
            extra_images.append(val)

    is_official = row.get("is_official_shop") == "Official shop"
    is_preferred = row.get("is_preferred_shop") == "Preferred shop"
    shop_bonus = 1.25 if is_official else (1.12 if is_preferred else 1.0)

    # Higher sold & rating, plus lower price, plus shop trust
    popularity = math.log10(sold + 1) * (rating / 5.0)
    affordability = 1.0 / (max(sale_price, 10.0) ** 0.30)
    score = popularity * affordability * shop_bonus * (1.0 + min(discount, 70) / 200.0)

    return {
        "itemid": row.get("itemid", ""),
        "shopid": row.get("shopid", ""),
        "title": title,
        "category": " > ".join(
            x for x in [row.get("global_category1", ""), row.get("global_category2", ""), row.get("global_category3", "")] if x
        ),
        "price": orig_price,
        "sale_price": sale_price,
        "discount_percentage": discount,
        "item_sold": sold,
        "item_rating": rating,
        "shop_name": (row.get("shop_name") or "").strip(),
        "shop_type": "Official" if is_official else ("Preferred" if is_preferred else "Standard"),
        "image_link": image_link,
        "images": extra_images[:5],
        "product_link": product_link,
        "description": (row.get("description") or "").strip()[:500],
        "score": round(score, 4),
    }


def stream_and_pick(
    feed_url: str,
    affiliate_id: str,
    max_mb: int = 80,
    top_n: int = 50,
    min_price: float = 25.0,
    max_price: float = 499.0,
    min_sold: int = 200,
    min_rating: float = 4.8,
    category_filter: str = "",
) -> dict[str, Any]:
    """Stream feed CSV over HTTP up to max_mb (0 = full file) and extract top picks."""
    req = urllib.request.Request(feed_url, headers={"User-Agent": "Mozilla/5.0"})
    scanned_rows = 0
    matched_rows = 0
    candidates: list[dict[str, Any]] = []
    max_bytes = max_mb * 1024 * 1024 if max_mb > 0 else 0
    cat_kw = category_filter.lower().strip()

    with urllib.request.urlopen(req, timeout=120) as resp:
        text_stream = io.TextIOWrapper(resp, encoding="utf-8-sig", errors="replace", newline="")
        reader = csv.DictReader(text_stream)
        bytes_approx = 0
        for row in reader:
            scanned_rows += 1
            bytes_approx += sum(len(str(v)) for v in row.values() if v) + 50
            if max_bytes and bytes_approx > max_bytes:
                break
            if cat_kw:
                cat_str = " ".join([
                    row.get("global_category1", ""),
                    row.get("global_category2", ""),
                    row.get("global_category3", ""),
                    row.get("title", ""),
                ]).lower()
                if cat_kw not in cat_str:
                    continue
            scored = score_product(row, min_price, max_price, min_sold, min_rating)
            if scored is not None:
                matched_rows += 1
                scored["affiliate_link"] = build_affiliate_link(scored["product_link"], affiliate_id)
                candidates.append(scored)
                # Keep memory bounded when scanning multi-GB feeds
                if len(candidates) > top_n * 20:
                    candidates.sort(key=lambda x: x["score"], reverse=True)
                    candidates = candidates[: top_n * 5]
            if scanned_rows % 25000 == 0:
                print(
                    f"Scanned {scanned_rows:,} rows (~{bytes_approx/(1024*1024):.1f} MB), matched {matched_rows:,}...",
                    flush=True,
                )

    candidates.sort(key=lambda x: x["score"], reverse=True)
    top_picks = candidates[:top_n]
    return {
        "scanned_rows": scanned_rows,
        "matched_rows": matched_rows,
        "affiliate_id_configured": bool(affiliate_id.strip()),
        "top_picks": top_picks,
    }


def main() -> int:
    subai.load_dotenv(DOTENV_PATH)
    parser = argparse.ArgumentParser(prog="feed_picker", description="Stream Shopee Datafeed & pick cheap popular items")
    parser.add_argument("--url", default=os.environ.get("SHOPEE_DATAFEED_URL", DEFAULT_FEED_URL))
    parser.add_argument("--max-mb", type=int, default=80, help="MB to stream from feed (0 = full 4GB feed)")
    parser.add_argument("--top", type=int, default=30, help="Number of top picks to save")
    parser.add_argument("--min-price", type=float, default=25.0)
    parser.add_argument("--max-price", type=float, default=499.0)
    parser.add_argument("--min-sold", type=int, default=200)
    parser.add_argument("--min-rating", type=float, default=4.8)
    parser.add_argument("--category", default="", help="Optional keyword filter (e.g. electronics, stationery, home)")
    args = parser.parse_args()

    affiliate_id = os.environ.get("SHOPEE_AFFILIATE_ID", "").strip()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    result = stream_and_pick(
        feed_url=args.url,
        affiliate_id=affiliate_id,
        max_mb=args.max_mb,
        top_n=args.top,
        min_price=args.min_price,
        max_price=args.max_price,
        min_sold=args.min_sold,
        min_rating=args.min_rating,
        category_filter=args.category,
    )
    TOP_PICKS_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Done! Scanned {result['scanned_rows']:,} rows, matched {result['matched_rows']:,}, "
        f"saved top {len(result['top_picks'])} to {TOP_PICKS_PATH}"
    )
    if not result["affiliate_id_configured"]:
        print("WARNING: SHOPEE_AFFILIATE_ID is not set in .env yet — links contain placeholder ID.")
    for idx, p in enumerate(result["top_picks"][:10], 1):
        print(
            f"{idx:2d}. [{p['sale_price']:.0f} THB | -{p['discount_percentage']}% | sold={p['item_sold']:,} | "
            f"★{p['item_rating']} | {p['shop_type']}] {p['title'][:70]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
