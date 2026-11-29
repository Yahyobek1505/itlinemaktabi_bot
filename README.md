# IT Line maktabi — e'lon boti

Admin botga shaxsiy chatda xabar yuboradi, bot ko'rinishini ko'rsatadi va tasdiqlangandan so'ng
o'zi admin bo'lgan **barcha guruhlarga** yuboradi. Har bir e'lon oxiriga imzo qo'shiladi:
`— Administrator: Ism Familiya`.

## Imkoniyatlar (MVP)
- Matn (formatlash bilan), rasm, video, fayl, audio, ovozli xabar, GIF, albom, stiker va boshqalar
- Yuborishdan oldin ko'rinishi va "✅ Yuborish / ❌ Bekor qilish" tugmalari
- Yuborish holati va hisobot: nechta guruhga ketdi, qaysilarida xato bo'ldi va nima sababdan
- Guruhlar avtomatik ro'yxatga olinadi (bot qo'shilganda / admin qilinganda / chiqarilganda)
- **Xavfsizlik:** faqat `ADMIN_IDS` dagi odamlar e'lon yubora oladi. Botni begona odam o'z guruhiga
  qo'shsa, e'lon u yerga avtomatik bormaydi: adminlarga "Tasdiqlash / Rad etish" tugmasi keladi
- Telegram tezlik limitlariga rioya qilinadi, flood xatosida kutib qayta yuboriladi
- Guruh supergroup'ga aylanib ID'si o'zgarsa, avtomatik yangilanadi

## Buyruqlar
| Qayerda | Buyruq | Vazifasi |
|---|---|---|
| Bot bilan shaxsiy chat | `/groups` | e'lon boradigan guruhlar ro'yxati |
| | `/cancel` | tayyorlangan e'lonni bekor qilish |
| | `/help` | yordam |
| Guruh ichida | `/register` | bot avvaldan bor guruhni ro'yxatga olish (faqat admin yozadi) |

Admin bo'lmagan odam botga yozsa, bot unga uning Telegram ID'sini ko'rsatadi; yangi adminni
`ADMIN_IDS` ga qo'shishda shu qulay.

## Sozlash
```bash
cp .env.example .env
nano .env        # BOT_TOKEN, ADMIN_IDS, WEBHOOK_HOST, WEBHOOK_SECRET
```
`WEBHOOK_SECRET` uchun: `openssl rand -hex 32`.
`.env` git'ga tushmaydi (`.gitignore` da).

## Lokal sinov (polling)
`.env` da `WEBHOOK_HOST` ni bo'sh qoldiring:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m bot.main
.venv/bin/python -m pytest     # testlar
```

## Serverga qo'yish (webhook)

### 1. DNS
Subdomen (masalan `bot.example.uz`) uchun A yozuvi serveringiz IP manziliga.

### 2a. Docker bilan
```bash
git clone <repo> /opt/itlinemaktabi_bot && cd /opt/itlinemaktabi_bot
cp .env.example .env && nano .env
sudo chown -R 1000:1000 data     # konteyner 1000-foydalanuvchi nomidan bazaga yozadi
docker compose up -d --build
docker compose logs -f
```

### 2b. Docker'siz (systemd)
```bash
sudo useradd --system --home /opt/itlinemaktabi_bot itline
git clone <repo> /opt/itlinemaktabi_bot && cd /opt/itlinemaktabi_bot
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
sudo chown -R itline /opt/itlinemaktabi_bot
sudo cp deploy/itline-bot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now itline-bot
journalctl -u itline-bot -f
```

### 3. nginx + SSL
```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/itline-bot   # server_name ni o'zgartiring
sudo ln -s /etc/nginx/sites-available/itline-bot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d bot.example.uz
```
Tekshirish: `curl https://bot.example.uz/health` → `ok`.

### 4. Guruhlarga ulash
1. Admin botga `/start` yozadi (bot adminlarga xabar yubora olishi uchun).
2. Botni har bir guruhga qo'shing va **admin** qiling (kerakli huquqlar: xabar yuborish, pin qilish).
3. Bot avvaldan guruhda bo'lsa, guruhda `/register` deb yozing.
4. Botga `/groups` yozib, ro'yxatni tekshiring.
5. Avval 1–2 ta test guruhda sinab ko'ring.

## Tuzilishi
```
bot/
  main.py              ishga tushirish (webhook / polling)
  config.py            .env o'qish
  filters.py           admin tekshiruvi
  handlers/admin.py    e'lon qabul qilish, preview, tasdiqlash
  handlers/groups.py   guruhlarni ro'yxatga olish va tasdiqlash
  services/content.py  xabarni imzo bilan tayyorlash
  services/broadcast.py  guruhlarga yuborish, limitlar, hisobot
  db/database.py       SQLite
deploy/                nginx va systemd namunalari
tests/                 testlar
```

## Keyingi bosqichlar
- Guruhlarni toifalarga bo'lish va tanlab yuborish
- Muhim e'lonni pin qilish
- Yuborilgan e'lonni hamma guruhdan o'chirish/tahrirlash (xabar ID'lari bazada saqlanadi)
- Kechiktirilgan va takrorlanuvchi xabarlar (oylik to'lov eslatmasi), shablonlar
