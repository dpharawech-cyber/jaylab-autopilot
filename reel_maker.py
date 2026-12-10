#!/usr/bin/env python3
"""
reel_maker.py - Generate a 9:16 (1080x1920) vertical sales video (.mp4) for Facebook Reels / TikTok:
1. Uses AI (Claude / Groq fallback) to write a punchy 15-20s Thai spoken voiceover script.
2. Synthesizes natural Thai voiceover via edge-tts (th-TH-NiwatNeural).
3. Renders a 1080x1920 JayLab branded frame via headless Chromium/Chrome/Edge.
4. Downloads multi-angle Shopee product photos and animates them with ffmpeg Ken Burns zoom
   inside the frame, synced to the voiceover audio.
"""

from __future__ import annotations

import asyncio
import html
import json
import pathlib
import subprocess
import sys
import tempfile
import urllib.request
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
SUBAI_DIR = ROOT_DIR if (ROOT_DIR / "subai.py").is_file() else ROOT_DIR.parent / "ai-team-cli"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(SUBAI_DIR))
import subai  # type: ignore  # noqa: E402
import card_maker  # type: ignore  # noqa: E402


def generate_voiceover_script(item: dict[str, Any]) -> dict[str, str]:
    """Generate a short 15-20s spoken Thai Reels script + 5-word card headline."""
    subai.load_dotenv(ROOT_DIR / ".env")
    subai.load_dotenv(ROOT_DIR.parent / "ai-team-cli" / ".env")
    cfg = subai.load_config(SUBAI_DIR / "workers.json")

    prompt = (
        f"สินค้า: {item['title']}\n"
        f"ราคาขาย: {item['sale_price']:.0f} บาท (จาก {item.get('price', item['sale_price']):.0f} บาท, ลด {item.get('discount_percentage', 0)}%)\n"
        f"คะแนนรีวิว: {item['item_rating']}/5 | ยอดขาย: {item['item_sold']:,} ชิ้น | ร้าน: {item['shop_type']}\n"
        f"รายละเอียด: {item.get('description', '')[:300]}\n\n"
        "คำสั่ง: เขียนบทพากย์เสียงภาษาไทยสำหรับคลิปสั้น 9:16 (ความยาวอ่านออกเสียงประมาณ 15-18 วินาที, ประมาณ 50-70 คำ):\n"
        "- เปิด 3 วินาทีแรกด้วยประโยคหยุดนิ้ว\n"
        "- เล่าจุดเด่นสำคัญ 2 อย่าง + ราคาโปรและยอดรีวิวจริง (ห้ามแต่งสเปกเพิ่ม)\n"
        "- ปิดท้ายด้วย 'พิกัดร้านแท้แปะไว้ในคอมเมนต์นะครับ'\n"
        "- เขียนเป็นภาษาพูดล้วนๆ ไม่มีวงเล็บ ไม่มีอีโมจิ ไม่ใส่ชื่อฉาก เพื่อให้โปรแกรมอ่านออกเสียงได้ลื่นไหล\n"
        'ตอบกลับเป็น JSON object เท่านั้น: {"headline": "พาดหัว 4-6 คำ", "script": "บทพูดล้วนๆ"}'
    )
    for worker in ["claude-copywriter", "claude-fast", "groq-smart", "groq-fast", "openrouter-heavy"]:
        try:
            res = subai.run_worker_task(cfg, worker_name=worker, prompt=prompt, max_tokens=350)
            raw = res["content"].strip()
            import re
            m = re.search(r"\{[\s\S]*\}", raw)
            if m:
                data = json.loads(m.group(0))
                if data.get("script"):
                    return {
                        "headline": str(data.get("headline") or item["title"][:35]).strip(),
                        "script": str(data["script"]).strip(),
                        "worker": worker,
                    }
        except Exception:  # noqa: BLE001
            continue
    return {
        "headline": item["title"][:35],
        "script": (
            f"ใครกำลังหาของคุ้มตัวนี้ลองดูเลยครับ {item['title'][:45]} "
            f"ตอนนี้ลดเหลือ {item['sale_price']:.0f} บาท ได้รีวิว {item['item_rating']} เต็มห้า "
            f"ยอดขายกว่า {item['item_sold']:,} ชิ้นแล้ว พิกัดร้านแท้แปะไว้ในคอมเมนต์นะครับ"
        ),
        "worker": "fallback",
    }


async def _synthesize_tts(text: str, out_mp3: pathlib.Path, voice: str = "th-TH-NiwatNeural") -> None:
    import edge_tts
    comm = edge_tts.Communicate(text, voice=voice, rate="+8%")
    await comm.save(str(out_mp3))


def get_audio_duration(audio_path: pathlib.Path) -> float:
    """Measure exact MP3 duration in seconds via ffprobe."""
    res = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path),
        ],
        capture_output=True, text=True, check=True,
    )
    return max(6.0, float(res.stdout.strip()))


def build_reel_bg_html(
    headline: str,
    sale_price: float,
    orig_price: float,
    discount_pct: int,
    rating: float,
    sold: int,
    shop_type: str,
) -> str:
    """9:16 (1080x1920) JayLab frame with clean white stage box at y=310..1230 (x=80..1000)."""
    hl = html.escape(headline.strip()[:60])
    shop_badge = "Official Mall" if shop_type == "Official" else ("ร้านแนะนำ" if shop_type == "Preferred" else "คัดแล้ว")
    discount_badge = f"ลด {discount_pct}%" if discount_pct >= 5 else "ดีลคุ้ม"
    orig_html = f'<span class="orig-price">฿{orig_price:,.0f}</span>' if orig_price > sale_price else ""

    return f"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    background: #090f1d;
    font-family: "Segoe UI", "Leelawadee UI", "Noto Sans Thai", "Tahoma", "Waree", "Garuda", sans-serif;
  }}
  .frame {{
    position: relative;
    width: 1080px;
    height: 1920px;
    background:
      radial-gradient(circle at 20% 10%, rgba(16, 185, 129, 0.24) 0%, transparent 40%),
      radial-gradient(circle at 80% 90%, rgba(6, 182, 212, 0.20) 0%, transparent 40%),
      linear-gradient(165deg, #090f1d 0%, #0f172a 100%);
  }}
  .top-bar {{
    position: absolute;
    top: 150px;
    left: 60px;
    right: 60px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .brand {{
    display: inline-flex;
    align-items: center;
    gap: 14px;
    background: rgba(15, 23, 42, 0.9);
    border: 2px solid rgba(52, 211, 153, 0.5);
    border-radius: 999px;
    padding: 12px 26px;
  }}
  .brand-name {{ font-size: 34px; font-weight: 800; color: #fff; }}
  .brand-name span {{ color: #34d399; }}
  .shop-pill {{
    font-size: 24px; font-weight: 700; color: #cffafe;
    background: rgba(6, 182, 212, 0.25);
    border: 1px solid rgba(34, 211, 238, 0.5);
    border-radius: 999px; padding: 6px 18px;
  }}
  .deal-pill {{
    background: linear-gradient(135deg, #ef4444 0%, #f97316 100%);
    color: #fff; font-size: 36px; font-weight: 800;
    padding: 14px 32px; border-radius: 999px;
    box-shadow: 0 12px 30px rgba(239, 68, 68, 0.4);
  }}
  .stage-box {{
    position: absolute;
    top: 290px;
    left: 60px;
    width: 960px;
    height: 960px;
    background: #ffffff;
    border-radius: 40px;
    box-shadow: 0 28px 60px rgba(0, 0, 0, 0.55);
  }}
  .bottom-panel {{
    position: absolute;
    top: 1290px;
    left: 60px;
    right: 60px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }}
  .price-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: rgba(15, 23, 42, 0.92);
    border: 2px solid #34d399;
    border-radius: 28px;
    padding: 22px 32px;
  }}
  .price-left {{ display: flex; align-items: baseline; gap: 18px; }}
  .sale-price {{ font-size: 68px; font-weight: 900; color: #34d399; line-height: 1; }}
  .orig-price {{ font-size: 34px; font-weight: 600; color: #94a3b8; text-decoration: line-through; }}
  .rating-pill {{
    font-size: 30px; font-weight: 800; color: #fbbf24;
    background: rgba(251, 191, 36, 0.14);
    border: 1px solid rgba(251, 191, 36, 0.4);
    border-radius: 999px; padding: 10px 24px;
  }}
  .headline {{
    font-size: 46px; font-weight: 800; color: #f8fafc; line-height: 1.3;
    text-align: center; padding: 0 10px;
  }}
  .cta-bar {{
    background: linear-gradient(135deg, #10b981 0%, #06b6d4 100%);
    color: #06281e; font-size: 34px; font-weight: 900;
    text-align: center; padding: 20px 28px; border-radius: 999px;
    box-shadow: 0 14px 32px rgba(16, 185, 129, 0.35);
  }}
  .sub-meta {{
    text-align: center; font-size: 26px; font-weight: 600; color: #94a3b8;
  }}
</style>
</head>
<body>
  <div class="frame">
    <div class="top-bar">
      <div class="brand">
        <div class="brand-name">Jay<span>Lab</span></div>
        <div class="shop-pill">{html.escape(shop_badge)}</div>
      </div>
      <div class="deal-pill">{html.escape(discount_badge)}</div>
    </div>

    <div class="stage-box"></div>

    <div class="bottom-panel">
      <div class="price-row">
        <div class="price-left">
          <div class="sale-price">฿{sale_price:,.0f}</div>
          {orig_html}
        </div>
        <div class="rating-pill">★ {rating:.2f} · ขายแล้ว {sold:,}+</div>
      </div>
      <div class="headline">{hl}</div>
      <div class="cta-bar">👇 กดพิกัดร้านแท้ในคอมเมนต์</div>
      <div class="sub-meta">วิเคราะห์สเปก & คัดจากรีวิวผู้ใช้จริง</div>
    </div>
  </div>
</body>
</html>
"""


def render_reel_video(item: dict[str, Any], out_mp4: pathlib.Path) -> dict[str, Any]:
    """Generate 9:16 (1080x1920) MP4 sales Reel for a Shopee product."""
    browser = card_maker.find_browser_binary()
    if not browser:
        raise RuntimeError("No headless Chrome/Edge binary found for rendering Reel frame.")

    script_info = generate_voiceover_script(item)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="jaylab_reel_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        audio_path = tmp / "voice.mp3"
        asyncio.run(_synthesize_tts(script_info["script"], audio_path))
        duration = get_audio_duration(audio_path) + 0.6

        # Render 1080x1920 background frame
        bg_html = tmp / "bg.html"
        bg_png = tmp / "bg.png"
        profile_dir = tmp / "profile"
        profile_dir.mkdir(exist_ok=True)
        bg_html.write_text(
            build_reel_bg_html(
                headline=script_info["headline"],
                sale_price=float(item["sale_price"]),
                orig_price=float(item.get("price") or item["sale_price"]),
                discount_pct=int(item.get("discount_percentage") or 0),
                rating=float(item.get("item_rating") or 4.8),
                sold=int(item.get("item_sold") or 0),
                shop_type=str(item.get("shop_type") or "Standard"),
            ),
            encoding="utf-8",
        )
        subprocess.run(
            [
                browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                f"--user-data-dir={profile_dir}", "--hide-scrollbars",
                "--force-device-scale-factor=1", "--window-size=1080,1920",
                f"--screenshot={bg_png}", bg_html.as_uri(),
            ],
            capture_output=True, text=True, check=True, timeout=45,
        )

        # Download up to 4 product images & normalize to 920x920 white-padded PNGs via Pillow
        from PIL import Image
        urls = item.get("images") or [item["image_link"]]
        slide_paths: list[pathlib.Path] = []
        for idx, u in enumerate(urls[:4]):
            try:
                raw_img = tmp / f"raw_{idx}"
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw_img.write_bytes(resp.read())
                im = Image.open(raw_img).convert("RGB")
                im.thumbnail((920, 920), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (920, 920), (255, 255, 255))
                ox = (920 - im.width) // 2
                oy = (920 - im.height) // 2
                canvas.paste(im, (ox, oy))
                sp = tmp / f"slide_{idx}.png"
                canvas.save(sp)
                slide_paths.append(sp)
            except Exception:  # noqa: BLE001
                continue

        if not slide_paths:
            raise RuntimeError("Could not download any product images for Reel.")

        # Build Ken Burns animated clips for each slide, concat, overlay onto 1080x1920 bg_png
        fps = 30
        n_slides = len(slide_paths)
        per_slide = duration / n_slides
        frames_per_slide = max(45, int(per_slide * fps))

        cmd = ["ffmpeg", "-y", "-loop", "1", "-t", f"{duration:.2f}", "-i", str(bg_png)]
        for sp in slide_paths:
            cmd.extend(["-i", str(sp)])
        cmd.extend(["-i", str(audio_path)])

        filter_parts = []
        concat_inputs = []
        for i in range(n_slides):
            in_idx = i + 1
            # Slow smooth zoom-in from 1.0 to 1.12 centered
            filter_parts.append(
                f"[{in_idx}:v]scale=1840:1840,"
                f"zoompan=z='min(1.12,1+0.0008*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames_per_slide}:s=920x920:fps={fps},setsar=1[v{i}]"
            )
            concat_inputs.append(f"[v{i}]")

        filter_parts.append(f"{''.join(concat_inputs)}concat=n={n_slides}:v=1:a=0[slides]")
        filter_parts.append("[0:v][slides]overlay=80:310:shortest=1[outv]")

        audio_idx = n_slides + 1
        cmd.extend([
            "-filter_complex", ";".join(filter_parts),
            "-map", "[outv]",
            "-map", f"{audio_idx}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            str(out_mp4),
        ])
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120)

    return {
        "mp4_path": str(out_mp4),
        "duration_sec": round(duration, 2),
        "slides_used": len(slide_paths),
        "headline": script_info["headline"],
        "script": script_info["script"],
        "worker": script_info["worker"],
    }


if __name__ == "__main__":
    # Quick CLI test using saved top_picks.json item #1 or sample item
    import feed_picker
    picks_file = feed_picker.TOP_PICKS_PATH
    if picks_file.is_file():
        picks = json.loads(picks_file.read_text(encoding="utf-8-sig")).get("top_picks", [])
        test_item = next((p for p in picks if p["itemid"] == "51200724518"), picks[-1])
    else:
        test_item = {
            "itemid": "test",
            "title": "GOOJODOQ ขาตั้งคอมพิวเตอร์ โลหะผสมอลูมิเนียม",
            "sale_price": 140,
            "price": 298,
            "discount_percentage": 53,
            "item_rating": 4.87,
            "item_sold": 1162,
            "shop_type": "Official",
            "image_link": "https://cf.shopee.co.th/file/th-11134207-81zti-mqpoxq0dkzy8ab",
            "images": ["https://cf.shopee.co.th/file/th-11134207-81zti-mqpoxq0dkzy8ab"],
        }
    out = ROOT_DIR / "output" / "reels" / f"{test_item['itemid']}.mp4"
    res = render_reel_video(test_item, out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
