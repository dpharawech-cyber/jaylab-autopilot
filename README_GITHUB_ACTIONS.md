# ตั้งค่า GitHub Actions (รันอัตโนมัติ 24/7 แม้ปิดคอมพิวเตอร์)

โปรเจกต์นี้ตั้ง Workflow ไว้ที่ `.github/workflows/jaylab_autopilot.yml` แล้ว
จะทำงานวันละ 2 รอบ: **11:30 น.** (`04:30 UTC`) และ **19:30 น.** (`12:30 UTC`)

## ขั้นตอนนำขึ้น GitHub
1. สร้าง **Private Repository** ใหม่บน GitHub (เช่น `jaylab-autopilot`)
2. Push โค้ดจากโฟลเดอร์นี้ขึ้น GitHub *(ไฟล์ `.env` ถูกกันไว้ใน `.gitignore` แล้ว จะไม่หลุดขึ้น GitHub)*
3. ในหน้า GitHub Repository ไปที่ **Settings → Secrets and variables → Actions → New repository secret** แล้วเพิ่ม Secrets 7 ตัวนี้ (เอาค่าจาก `.env` ของโปรเจกต์นี้และ `../ai-team-cli/.env`):
   - `FB_PAGE_ID`
   - `FB_PAGE_ACCESS_TOKEN`
   - `SHOPEE_AFFILIATE_ID`
   - `SHOPEE_DATAFEED_URL`
   - `GROQ_API_KEY`
   - `OPENROUTER_API_KEY`
   - `ZAI_API_KEY`
4. เข้าแท็บ **Actions** → เลือก **JayLab Shopee Affiliate Autopilot** → กด **Run workflow** (เลือก `dry_run: true` ก่อนเพื่อทดสอบ)
