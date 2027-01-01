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
| `/setrules` | Ichki tartib-intizom qoidalarini yuklash (.docx yoki .pdf) |
| `/stats` | Ota-onalar tasdig'i statistikasi |
| `/pending` | Telefon orqali tasdiq kutayotganlar |
| `/export` | Tasdiqlar Excel hisoboti |
| `/topilmadi` | Platformada o'quvchiga bog'lanmagan tasdiqlar. Bunday tasdiq kelishi bilan bot adminlarga o'zi ham «⚠️ Platformada topilmadi» xabarini yuboradi. «❌ Tasdiqni bekor qilish» tugmasi tasdiqni bekor qiladi: ota-onaga xabar boradi va u ro'yxatdan o'tishning boshidan (ism-familiyadan) qayta boshlaydi |
| `/otaona` | Ota-ona sifatida sinab ko'rish (`/reset` — qaytadan, `/admin` — qaytish) |
| `/cancel` | Tayyorlangan e'lonni bekor qilish |
| `/help` | Yordam |

### Guruh qo'shish

- Botni guruhga qo'shib, **admin** qiling. Bot buni o'zi sezadi va adminlarga xabar beradi.
- Bot oldindan turgan guruhlarda bir marta `/register` yozing (guruh adminlari yoki botning
  adminlari yoza oladi).
- Bot guruhdan chiqarilsa, ro'yxatdan o'zi olib tashlanadi.

Admin bo'lmagan foydalanuvchi botga `/start` yozsa, bot uning Telegram ID'sini ko'rsatadi —
yangi adminni `.env` dagi `ADMIN_IDS` ga qo'shish uchun shu ID kerak.

## Ota-onalar qoidalar tasdig'i

Ota-ona botga `/start` bosadi, qoidalarni o'qiydi, ma'lumotlarini kiritadi va uch usuldan birida
roziligini tasdiqlaydi: yozma («Roziman, Familiya Ism»), ovozli xabar yoki administratorga qo'ng'iroq.
Har bir tasdiq kartochka bo'lib adminlarga (yoki `CONSENT_CHAT_ID` guruhiga) tushadi.

**ITLINE platformasi bilan ulanish** (`PLATFORM_URL`, `PLATFORM_KEY`):

- ota-ona ism-familiyasini yozib, raqamini «📱 Raqamimni yuborish» bilan ulashsa, bot platformadan unga
  biriktirilgan **hamma** farzandlarni topib ko'rsatadi (har farzandga ota-ona alohida yozuv bilan kiritilgan
  bo'lsa ham, familiya-ism bo'yicha bir oila deb topiladi). Ota-ona «✖️ farzandim emas» bilan keraksizini
  olib tashlab, ro'yxatni tasdiqlaydi — ism va sinfni qo'lda yozmaydi. Qo'lda yozilgan raqam bilan qidirilmaydi;
- sinf tugmalari platformadagi sinflardan olinadi;
- har bir tasdiq platformaning **Hisobotlar → Qoidalar tasdig'i** checklistiga darhol tushadi
  (bitta ota-ona — uning hamma farzandlari belgilanadi), yuborilmay qolsa har daqiqada qayta yuboriladi; platformada «Bekor qilish» bosilsa, bot bir daqiqa ichida ota-onaga xabar beradi va uni qaytadan ro'yxatdan o'tkazadi;
- har kuni `DAILY_REPORT_AT` (standart 20:00) da adminlarga kunlik hisobot keladi.

Batafsil: platforma repozitoriyasidagi `docs/BOT-INTEGRATSIYA.md`.
Platforma ulanmagan bo'lsa bot mustaqil ishlaydi (farzandlar qo'lda kiritiladi, sinflar `CLASSES` dan).

## Davomat xabarlariga ulanish (QR-kod)

Maktab har o'quvchi uchun QR-kod chop etadi (platforma: «Qabulxona → Ota-onalar»). Ota-ona uni skanerlaydi, kim ekanini
tanlaydi, ism-familiyasini yozadi va raqamini yuboradi. Farzand kelmasa yoki kechiksa, xabarni platformaning o'zi shu bot
nomidan yuboradi. `/baholar` (yoki «📊 Baholar») — farzandning haftalik va chorak baholari, davomati; matnni platforma
tayyorlaydi. `/stop` — farzanddan uzilish. Bot tokeni almashtirilsa, platformada ham yangilash kerak.

## Lokal ishga tushirish

```
pip install -r requirements.txt
copy .env.example .env      # BOT_TOKEN va ADMIN_IDS ni to'ldiring
python -m bot.main
```

Diqqat: bitta token bilan bir vaqtda faqat bitta joyda ishlatish mumkin. Bot serverda ishlab
turgan bo'lsa, lokal nusxa xato beradi (`Conflict: terminated by other getUpdates request`).

Tekshiruv (Telegram'siz): `python -m tests.smoke_test`, `python -m tests.parents_test` va
`python -m tests.links_test`, `python -m tests.grades_test`.
Platforma bilan birga: `python -m tests.platform_test` (fayl boshida qanday ishga tushirish yozilgan).

## Vercel + Neon (serverless, bepul)

Bot Vercel'da **webhook** rejimida ishlaydi: doimiy ishlab turadigan server yo'q, Telegram har xabarni
`/api/webhook` ga yuboradi. Ma'lumotlar **Neon** (Postgres) bazasida. Kod: `bot/webhook.py`, `api/index.py`, `vercel.json` (rewrite yo'q: Vercel so'rovni asl manzili bilan uzatadi).

1. **Neon**: loyiha yarating (region — Frankfurt, `aws-eu-central-1`), ulanish manzilini (`postgresql://...?sslmode=require`) oling.
2. **Vercel**: shu repozitoriyani import qiling (Framework: Other). Environment Variables:
   `BOT_TOKEN`, `ADMIN_IDS`, `DATABASE_URL` (Neon), `WEBHOOK_SECRET`, `CRON_SECRET`, qolganlari — `.env.example` dagidek
   (`SIGNATURE`, `ADMIN_PHONE`, `CONSENT_CHAT_ID`, `CLASSES`, `PLATFORM_URL`, `PLATFORM_KEY`, `DAILY_REPORT_AT`).
3. Deploydan keyin **bir marta** webhook'ni o'rnating:
   ```
   curl -H "Authorization: Bearer $CRON_SECRET" https://<loyiha>.vercel.app/api/setup
   ```
   Javobda `"ok": true` va webhook manzili chiqadi. Shu paytdan VPS'dagi eski bot (polling) ishlamaydi — uni to'xtating.
4. Eski ma'lumotlar (guruhlar, tasdiqlar): VPS'dagi `itline.db` ni ko'chiring —
   `SOURCE_DB=itline.db DATABASE_URL='<Neon manzili>' python -m deploy.migrate_to_postgres`.
   Ko'chirilmasa, guruhlarda `/register` qayta yoziladi.

**Davriy ishlar.** Kunlik hisobot — Vercel Cron (`/api/cron/report`, har kuni 15:00 UTC = 20:00 Toshkent; bepul
tarifda soat ichida istalgan daqiqada keladi). Platformaga yuborilmay qolgan tasdiqlar va platformada bekor qilingan
tasdiqlar ish vaqtida har yangi xabarda tekshiriladi (10 daqiqada bir martadan ko'p emas). Aniqroq bo'lishi uchun tashqi
taymer (masalan cron-job.org) `/api/cron/sync` ni har 10 daqiqada `Authorization: Bearer <CRON_SECRET>` bilan chaqirishi mumkin.

**Farqlar.** Ovozli tasdiqlar diskka yozilmaydi — Telegram'da `file_id` bo'yicha saqlanadi va kartochka bilan
adminlarga yuboriladi. E'lon tasdig'i, albom qismlari va `/otaona` rejimi bazada saqlanadi.

Tekshiruv: `python -m tests.serverless_test` (`DATABASE_URL` bilan Postgres'da ham ishlaydi).

## Serverga joylash

1. Serverda: `git clone` → `/home/deploy/itlinemaktabi_bot`, u yerda `.env` yarating.
2. `bash ~/itlinemaktabi_bot/deploy/setup.sh` — venv, systemd xizmati (`itlinemaktabi-bot`)
   va kunlik zaxira nusxa.
3. GitHub → Settings → Secrets and variables → Actions:
   - Secrets: `SSH_PRIVATE_KEY`, `SSH_KNOWN_HOSTS`, `SSH_HOST`, `SSH_USER`
   - Variables: `DEPLOY_ENABLED` = `true`

   Shundan keyin `main` ga har bir push botni serverda avtomatik yangilaydi.

Loglar: `sudo journalctl -u itlinemaktabi-bot -f`
