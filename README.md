# AI Content + Affiliate Factory

ระบบผลิตคอนเทนต์ + แปะลิงก์ Affiliate แบบกึ่งอัตโนมัติ (ทำงานต่อยอดจากทีมลูกน้อง AI ฟรีใน `../ai-team-cli`)

## โครงสร้างการทำงาน (3 ขั้นตอน)
1. **วางกลยุทธ์มุมคอนเทนต์ (`groq-smart`):** คิดมุมเล่าเรื่องที่แก้ปัญหาคนดูจริง ไม่ซ้ำซาก
2. **กระจายงานผลิตแบบขนาน (`glm-writer`, `openrouter-heavy`, `groq-smart`):** สร้างทั้งสคริปต์ TikTok/Reels, โพสต์ Facebook/IG และบทความ SEO โดยใช้ตัวคั่น `{{AFFILIATE_LINK}}`
3. **แปะลิงก์แม่นยำ 100% + คิวตรวจ (`factory.py`):** แทนที่ลิงก์ Affiliate จริงจาก `catalog.json` อัตโนมัติ (ไม่ให้ AI พิมพ์ลิงก์เองกันลิงก์เพี้ยน) พร้อมข้อความเปิดเผย Affiliate และส่งออกเป็น `.md` + `queue.csv` ให้คุณตรวจก่อนโพสต์

## วิธีใช้งาน
```powershell
# 1. ดูรายการสินค้าใน catalog.json
python factory.py list

# 2. สั่งผลิตคอนเทนต์ (เช่น 2 มุม x 2 รูปแบบ = 4 ชิ้น)
python factory.py run --product ipad-stylus-study --angles 2 --formats tiktok_script facebook_post
```

## การปรับแต่ง
- แก้ไขหรือเพิ่มสินค้าและลิงก์ Shopee / Lazada / TikTok Shop / คอร์สของตัวเองใน `catalog.json`
- ปรับโทนเสียงแบรนด์หรือเปลี่ยนตัวลูกน้อง AI ใน `config.json`
