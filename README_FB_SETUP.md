# วิธีตั้งค่า Facebook Page เพื่อโพสต์อัตโนมัติ (ฟรี 100%)

ใช้ผ่าน **Meta Graph API** อย่างเป็นทางการ (ฟรี ไม่ต้องเสียรายเดือนให้ตัวกลาง)

## ขั้นตอนขอ `FB_PAGE_ID` และ `FB_PAGE_ACCESS_TOKEN`
1. เข้าเว็บ **Meta for Developers**: https://developers.facebook.com/apps/ (ล็อกอินบัญชี Facebook ที่เป็น **Admin** ของเพจนั้น)
2. กด **Create App** → เลือก Use Case เช่น **Other / Manage business integrations** (หรือ **Business**) → ตั้งชื่อ App (เช่น `MyPagePoster`)
3. เข้าหน้า **Graph API Explorer**: https://developers.facebook.com/tools/explorer/
   - มุมขวาช่อง **Meta App**: เลือก App ที่เพิ่งสร้าง
   - ช่อง **User or Page**: กด **Get Page Access Token** → เลือกเพจของคุณ และติ๊กอนุญาตสิทธิ์:
     - `pages_show_list`
     - `pages_read_engagement`
     - `pages_manage_posts`
     - `pages_manage_engagement` *(สำหรับคอมเมนต์แรกแปะลิงก์ Shopee อัตโนมัติ)*
   - กด **Generate Access Token**
4. **ดู `FB_PAGE_ID`:** ใน Graph API Explorer ช่องบนสุดพิมพ์ `me?fields=id,name` แล้วกด Submit (หรือดูใน Settings/About ของเพจ Facebook)
5. **นำค่ามาใส่ใน `.env`:** เปิดไฟล์ `.env` ในโฟลเดอร์นี้ แล้ววาง:
   ```env
   FB_PAGE_ID=เลข_ID_ของเพจ
   FB_PAGE_ACCESS_TOKEN=โทเคนที่ก๊อปปี้มา
   ```
6. **ทดสอบการเชื่อมต่อ (ยังไม่โพสต์จริง):**
   ```powershell
   python fb_poster.py verify
   ```

> **ทิปสำคัญ:** Token ที่กดจาก Graph API Explorer ตอนแรกจะหมดอายุใน 1–2 ชั่วโมง ถ้าอยากให้อยู่ได้นาน (60 วัน หรือ Never Expire สำหรับ Page Token) ให้นำ User Token ไปกด **Extend Access Token** ในหน้า [Access Token Debugger](https://developers.facebook.com/tools/debug/accesstoken/) แล้วดึง Page Token ใหม่อีกรอบครับ
