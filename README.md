# itlinemaktabi_bot — IT Line Maktabi e'lonlar boti

Administrator botga xabar yuboradi, bot uni **o'zi admin bo'lgan barcha sinf guruhlariga**
bir vaqtda tarqatadi: e'lonlar, ogohlantirishlar, to'lov eslatmalari va h.k.
Har bir xabar oxiriga imzo qo'shiladi (masalan, "📢 IT Line Maktabi ma'muriyati").

## Ishlash tartibi

1. Admin botga shaxsiy chatda xabar yozadi: matn, rasm, video, fayl, audio, ovozli xabar,
   GIF yoki albom. Formatlash (qalin, havola va h.k.) saqlanadi.
2. Bot xabar guruhlarda qanday ko'rinishini ko'rsatadi va necha guruhga borishini aytadi.
3. **✅ Yuborish** bosilsa, xabar guruhlarga ketadi, oxirida hisobot keladi: nechtasiga
   yuborildi, qaysilarida xato bo'ldi va nima sababdan.

### Buyruqlar (shaxsiy chatda, faqat adminlar uchun)

| Buyruq | Nima qiladi |
|---|---|
| `/groups` | E'lon boradigan guruhlar va bot admin bo'lmagan guruhlar |
| `/history` | Oxirgi 10 ta e'lon |
| `/cancel` | Tayyorlangan e'lonni bekor qilish |
| `/help` | Yordam |

### Guruh qo'shish

- Botni guruhga qo'shib, **admin** qiling. Bot buni o'zi sezadi va adminlarga xabar beradi.
- Bot oldindan turgan guruhlarda bir marta `/register` yozing (guruh adminlari yoki botning
  adminlari yoza oladi).
- Bot guruhdan chiqarilsa, ro'yxatdan o'zi olib tashlanadi.

Admin bo'lmagan foydalanuvchi botga `/start` yozsa, bot uning Telegram ID'sini ko'rsatadi —
yangi adminni `.env` dagi `ADMIN_IDS` ga qo'shish uchun shu ID kerak.

## Lokal ishga tushirish

```
pip install -r requirements.txt
copy .env.example .env      # BOT_TOKEN va ADMIN_IDS ni to'ldiring
python -m bot.main
```

Diqqat: bitta token bilan bir vaqtda faqat bitta joyda ishlatish mumkin. Bot serverda ishlab
turgan bo'lsa, lokal nusxa xato beradi (`Conflict: terminated by other getUpdates request`).

Tekshiruv (Telegram'siz): `python -m tests.smoke_test`

## Serverga joylash

1. Serverda: `git clone` → `/home/deploy/itlinemaktabi_bot`, u yerda `.env` yarating.
2. `bash ~/itlinemaktabi_bot/deploy/setup.sh` — venv, systemd xizmati (`itlinemaktabi-bot`)
   va kunlik zaxira nusxa.
3. GitHub → Settings → Secrets and variables → Actions:
   - Secrets: `SSH_PRIVATE_KEY`, `SSH_KNOWN_HOSTS`, `SSH_HOST`, `SSH_USER`
   - Variables: `DEPLOY_ENABLED` = `true`

   Shundan keyin `main` ga har bir push botni serverda avtomatik yangilaydi.

Loglar: `sudo journalctl -u itlinemaktabi-bot -f`
