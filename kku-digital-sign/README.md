# {{INSTITUTION}} Digital Sign Skill (`kku-digital-sign`)

สกิลสำหรับตั้งค่า **{{INSTITUTION}} Digital ID (`.p12` / `.pfx`) + Adobe Acrobat** และเซ็นเอกสาร PDF พร้อมลายเซ็นพื้นหลังโปร่งใส รองรับทั้ง **Windows** และ **macOS**

## 1. การติดตั้ง (สำหรับผู้รับ Skill)

1. แตกไฟล์ `kku-digital-sign.zip` ไปวางไว้ในโฟลเดอร์ Skills ของ AI Agent ที่ใช้งาน:
   - **Antigravity (macOS / Linux):** `~/.gemini/config/skills/kku-digital-sign/`
   - **Antigravity (Windows):** `%USERPROFILE%\.gemini\config\skills\kku-digital-sign\`
2. ติดตั้ง Python packages ที่จำเป็น (รันครั้งเดียว):
   ```bash
   pip install --upgrade pymupdf pillow "pyHanko[image-support]"
   ```

## 2. สิ่งที่ต้องเตรียม (ทำครั้งแรกครั้งเดียว)

1. เข้า **`https://i.kku.ac.th/`** ด้วยอีเมล มข. (`@kku.ac.th` / `@kkumail.com`)
2. ไปที่เมนู **Digital ID** แล้วดาวน์โหลด:
   - **Trusted ID** (`TUCTrustedCert.fdf`)
   - **Digital ID** (ไฟล์ `.p12` / `.pfx`) + จด/Copy **รหัสผ่าน Digital ID**
3. เตรียมลายเซ็นของคุณเอง เลือกได้ 2 วิธี:
   - **วิธีที่ 1:** เซ็นลงกระดาษขาวด้วยปากกาสีเข้ม แล้วถ่ายรูปส่งให้ AI (สคริปต์จะตัดพื้นหลังเป็นโปร่งใส 100% ให้อัตโนมัติ)
   - **วิธีที่ 2:** เปิดไฟล์ `assets/signature_pad.html` ในเบราว์เซอร์ วาดลายเซ็นด้วยเมาส์/แท็บเล็ต แล้วกดเซฟ PNG โปร่งใส

## 3. ตัวอย่างคำสั่งที่พิมพ์คุยกับ AI ได้เลย

- `"ช่วยตั้งค่า {{INSTITUTION}} Digital ID และทำลายเซ็นโปร่งใสจากรูปนี้ให้หน่อย"`
- `"เปิดหน้าวาดลายเซ็นให้หน่อย อยากทำลายเซ็นใหม่"`
- `"เซ็นไฟล์ PDF นี้ด้วย {{INSTITUTION}} Digital ID ให้หน่อย"`
- `"ช่วยตั้งค่า Trust Certificate ใน Adobe Acrobat ให้ขึ้นแถบเขียว"`

## โครงสร้างไฟล์

```text
kku-digital-sign/
├── SKILL.md                     # คู่มือ workflow หลักสำหรับ AI Agent
├── README.md                    # คู่มือเริ่มต้นสำหรับผู้ใช้ (Windows / macOS)
├── assets/
│   └── signature_pad.html       # กระดานวาดลายเซ็นออฟไลน์ (Export PNG โปร่งใส)
└── scripts/
    ├── prepare_signature.py     # ตัดพื้นหลังขาว -> PNG โปร่งใส + PDF สำหรับ Acrobat
    └── sign_pdf.py              # เซ็น PDF ด้วย .p12 (pyhanko) + ฝังภาพลายเซ็น + ตรวจ Render
```
