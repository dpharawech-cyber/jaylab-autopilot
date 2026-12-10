#!/usr/bin/env python3
"""
card_maker.py - Render a high-converting 1080x1080 "JayLab Deal Card" PNG
combining the Shopee product image with discount badge, trust stats, and clean Thai headline.
Uses headless Chromium/Chrome/Edge for crisp Thai typography and modern CSS layout.
"""

from __future__ import annotations

import html
import os
import pathlib
import shutil
import subprocess
import tempfile
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent


def find_browser_binary() -> str | None:
    """Locate Chrome, Chromium, or Edge binary across Windows and Linux."""
    candidates = [
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("msedge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidates:
        if c and pathlib.Path(c).is_file():
            return str(c)
    return None


def build_card_html(
    image_url: str,
    headline: str,
    sale_price: float,
    orig_price: float,
    discount_pct: int,
    rating: float,
    sold: int,
    shop_type: str,
    extra_images: list[str] | None = None,
    badge_text: str = "",
) -> str:
    """Build self-contained HTML for a 1080x1080 JayLab Deal Card (supports multi-angle showcase)."""
    hl = html.escape(headline.strip()[:65])
    img_esc = html.escape(image_url)
    thumbs = [u for u in (extra_images or []) if u and u != image_url][:2]
    shop_badge = "Official Mall" if shop_type == "Official" else ("ร้านแนะนำ" if shop_type == "Preferred" else "คัดแล้ว")
    discount_badge = f"ลด {discount_pct}%" if discount_pct >= 5 else "ดีลคุ้ม"
    orig_html = (
        f'<span class="orig-price">฿{orig_price:,.0f}</span>'
        if orig_price > sale_price
        else ""
    )
    thumbs_html = ""
    if thumbs:
        imgs_markup = "".join(f'<div class="thumb-box"><img src="{html.escape(u)}" alt="angle" /></div>' for u in thumbs)
        thumbs_html = f'<div class="thumbs-col">{imgs_markup}</div>'
    reason_chip = (
        f'<div class="stat-chip"><span class="check">⚡</span> {html.escape(badge_text[:36])}</div>'
        if badge_text.strip()
        else '<div class="stat-chip"><span class="check">👇</span> พิกัดร้านแท้ในคอมเมนต์</div>'
    )

    return f"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1080px;
    overflow: hidden;
    background: #090f1d;
    font-family: "Segoe UI", "Leelawadee UI", "Noto Sans Thai", "Tahoma", "Waree", "Garuda", sans-serif;
  }}
  .card {{
    position: relative;
    width: 1080px;
    height: 1080px;
    background:
      radial-gradient(circle at 18% 12%, rgba(16, 185, 129, 0.22) 0%, transparent 45%),
      radial-gradient(circle at 85% 88%, rgba(6, 182, 212, 0.18) 0%, transparent 45%),
      linear-gradient(155deg, #090f1d 0%, #0f172a 100%);
    padding: 36px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }}
  .top-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    z-index: 3;
  }}
  .brand {{
    display: inline-flex;
    align-items: center;
    gap: 12px;
    background: rgba(15, 23, 42, 0.88);
    border: 2px solid rgba(52, 211, 153, 0.45);
    border-radius: 999px;
    padding: 10px 24px;
    box-shadow: 0 10px 25px rgba(0, 0, 0, 0.35);
  }}
  .brand-name {{
    font-size: 30px;
    font-weight: 800;
    color: #ffffff;
    letter-spacing: -0.5px;
  }}
  .brand-name span {{
    color: #34d399;
  }}
  .shop-pill {{
    font-size: 22px;
    font-weight: 700;
    color: #cffafe;
    background: rgba(6, 182, 212, 0.22);
    border: 1px solid rgba(34, 211, 238, 0.45);
    border-radius: 999px;
    padding: 6px 18px;
  }}
  .deal-pill {{
    background: linear-gradient(135deg, #ef4444 0%, #f97316 100%);
    color: #ffffff;
    font-size: 32px;
    font-weight: 800;
    padding: 12px 28px;
    border-radius: 999px;
    box-shadow: 0 12px 28px rgba(239, 68, 68, 0.38);
  }}
  .image-stage {{
    position: relative;
    flex: 1;
    background: #ffffff;
    border-radius: 34px;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 16px;
    padding: 20px;
    box-shadow: 0 24px 50px rgba(0, 0, 0, 0.45);
  }}
  .hero-wrap {{
    flex: 1;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }}
  .hero-wrap img {{
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    border-radius: 18px;
  }}
  .thumbs-col {{
    width: 220px;
    height: 100%;
    display: flex;
    flex-direction: column;
    gap: 14px;
    flex-shrink: 0;
  }}
  .thumb-box {{
    flex: 1;
    background: #f8fafc;
    border: 2px solid #e2e8f0;
    border-radius: 20px;
    padding: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }}
  .thumb-box img {{
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    border-radius: 12px;
  }}
  .price-tag {{
    position: absolute;
    bottom: 22px;
    right: 22px;
    background: rgba(9, 15, 29, 0.92);
    border: 2px solid #34d399;
    border-radius: 24px;
    padding: 14px 26px;
    display: flex;
    align-items: baseline;
    gap: 14px;
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.45);
  }}
  .sale-price {{
    font-size: 54px;
    font-weight: 900;
    color: #34d399;
    line-height: 1;
  }}
  .orig-price {{
    font-size: 28px;
    font-weight: 600;
    color: #94a3b8;
    text-decoration: line-through;
  }}
  .footer {{
    background: rgba(15, 23, 42, 0.9);
    border: 1.5px solid rgba(148, 163, 184, 0.22);
    border-radius: 28px;
    padding: 24px 30px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .headline {{
    font-size: 40px;
    font-weight: 800;
    color: #f8fafc;
    line-height: 1.25;
  }}
  .stats {{
    display: flex;
    align-items: center;
    gap: 20px;
    flex-wrap: wrap;
    font-size: 24px;
    font-weight: 600;
    color: #cbd5e1;
  }}
  .stat-chip {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: rgba(30, 41, 59, 0.95);
    padding: 6px 16px;
    border-radius: 999px;
    border: 1px solid rgba(52, 211, 153, 0.25);
  }}
  .star {{ color: #fbbf24; }}
  .check {{ color: #34d399; }}
</style>
</head>
<body>
  <div class="card">
    <div class="top-bar">
      <div class="brand">
        <svg width="34" height="34" viewBox="0 0 240 240" fill="none">
          <rect x="88" y="30" width="64" height="14" rx="7" stroke="#34D399" stroke-width="14"/>
          <path d="M98 44V88L50 176C42 190 52 208 68 208H172C188 208 198 190 190 176L142 88V44" stroke="#22D3EE" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M74 148C94 138 112 158 134 148C149 141 159 143 167 149L181 175C185 183 179 194 170 194H70C61 194 55 183 59 175L74 148Z" fill="#10B981"/>
        </svg>
        <div class="brand-name">Jay<span>Lab</span></div>
        <div class="shop-pill">{html.escape(shop_badge)}</div>
      </div>
      <div class="deal-pill">{html.escape(discount_badge)}</div>
    </div>

    <div class="image-stage">
      <div class="hero-wrap"><img src="{img_esc}" alt="product" /></div>
      {thumbs_html}
      <div class="price-tag">
        <div class="sale-price">฿{sale_price:,.0f}</div>
        {orig_html}
      </div>
    </div>

    <div class="footer">
      <div class="headline">{hl}</div>
      <div class="stats">
        <div class="stat-chip"><span class="star">★</span> {rating:.2f}/5</div>
        <div class="stat-chip"><span class="check">✓</span> ขายแล้ว {sold:,}+ ชิ้น</div>
        {reason_chip}
      </div>
    </div>
  </div>
</body>
</html>
"""


def render_deal_card(
    item: dict[str, Any],
    headline: str,
    out_path: pathlib.Path,
    badge_text: str = "",
) -> pathlib.Path | None:
    """Render a 1080x1080 PNG deal card; returns out_path on success or None if unavailable."""
    browser = find_browser_binary()
    if not browser:
        return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    html_str = build_card_html(
        image_url=item["image_link"],
        headline=headline or item["title"],
        sale_price=float(item["sale_price"]),
        orig_price=float(item.get("price") or item["sale_price"]),
        discount_pct=int(item.get("discount_percentage") or 0),
        rating=float(item.get("item_rating") or 4.8),
        sold=int(item.get("item_sold") or 0),
        shop_type=str(item.get("shop_type") or "Standard"),
        extra_images=item.get("images") or [],
        badge_text=badge_text,
    )

    with tempfile.TemporaryDirectory(prefix="jaylab_card_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        html_file = tmp / "card.html"
        profile_dir = tmp / "profile"
        profile_dir.mkdir(exist_ok=True)
        html_file.write_text(html_str, encoding="utf-8")

        uri = html_file.as_uri()
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--user-data-dir={profile_dir}",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--window-size=1080,1080",
            f"--screenshot={out_path}",
            uri,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        if res.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 10_000:
            return out_path
    return None
