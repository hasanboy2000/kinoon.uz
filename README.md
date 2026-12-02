# KINOON

Flask orqali yozilgan KINOON kino va seriallar platformasi.

## Ishga tushirish

Windows PowerShell'da:

```powershell
cd D:\kino.uz
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm start
```

Brauzerda `http://127.0.0.1:5000` manzilini oching.

## Kirish sozlamalari

Google, Apple va Telegram orqali kirish uchun provider hisobidan olingan qiymatlar kerak. Ularni kodga, Git'ga yoki chatga yozmang. Lokal sozlash:

1. `.env.example` faylidan `.env` nusxa oling.
2. `.env` ichiga provider konsollaridan olingan qiymatlarni kiriting. `.env` Git'ga qo‘shilmaydi.
3. Serverni to‘xtatib qayta ishga tushiring; `.env` qiymatlari faqat server boshlanganda yuklanadi.

### Google orqali kirish

Google Cloud Console'da loyiha yarating, **Google Auth Platform**'da OAuth consent screen'ni sozlang va **Credentials → Create credentials → OAuth client ID → Web application** ni tanlang.

- Authorized JavaScript origin: `http://localhost:5000`
- Authorized redirect URI: `http://localhost:5000/auth/google/callback`
- Olingan Client ID va Client Secret'ni `.env` dagi `GOOGLE_CLIENT_ID` va `GOOGLE_CLIENT_SECRET` ga kiriting.
- Consent screen **Testing** holatida bo‘lsa, Google hisobingizni va sinovdan o‘tkazadigan odamlarni **Test users** ga qo‘shing.

Saytni `localhost` bilan ochsangiz callback ham `localhost` bo‘lishi kerak; `127.0.0.1` bilan ochsangiz Google Console'da va `.env` da ikkala manzilni ham aynan shunday moslang. Provider callback manzili belgilarigacha bir xil bo‘lishi shart.

### Apple va Telegram orqali kirish

- Apple Sign in uchun Apple Developer a'zoligi, Services ID, Team ID, Key ID va `.p8` private key fayli kerak. Qiymatlarni `.env` dagi `APPLE_*` qatorlariga kiriting. Apple sozlamasida callback URL'ni ham aynan moslang; Apple ko‘pincha ommaviy HTTPS domen talab qiladi.
- Telegram uchun BotFather'da bot yarating; username va tokenni `TELEGRAM_BOT_USERNAME`, `TELEGRAM_BOT_TOKEN` ga kiriting. BotFather'da sayt domenini biriktiring. Telegram login widget va webhook uchun ommaviy HTTPS domen kerak bo‘lishi mumkin; vaqtinchalik tunnel domeni o‘zgarsa, uni providerda qayta sozlash talab etiladi.
- ID va parol bilan hisob ochish/kirish provider kalitlarisiz ham ishlaydi.

`FLASK_SECRET_KEY` uchun uzun, taxmin qilib bo‘lmaydigan qiymat kiriting. Maxfiy kalitlarni chatga yubormang.

Deploy qilinganda `FLASK_SECRET_KEY` va Google/Apple `*_REDIRECT_URI` qiymatlarini haqiqiy HTTPS domeningizga moslang.

Apple va Telegram loginlari uchun ommaviy domen hamda provider tomonidagi sozlashlar talab qilinishi mumkin. Faqat localhost’da provider consent jarayonini to‘liq ishlatib bo‘lmaydi.

### Railway deploy va ijtimoiy kirish

`nixpacks.toml` Railway’da `main.py` modulidagi Flask ilovasini Gunicorn bilan ishga tushiradi va production rejimini yoqadi. Railway → loyiha → service → **Variables** bo‘limida quyidagilarni sozlang; qiymatlarni Git’ga yoki chatga kiritmang:

- Majburiy: `FLASK_SECRET_KEY` (kamida 32 belgili tasodifiy qiymat), `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
- Google: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI=https://kinoon.uz/auth/google/callback`. Google OAuth’da Authorized JavaScript origin sifatida `https://kinoon.uz`, redirect URI sifatida `https://kinoon.uz/auth/google/callback` ni qo‘shing.
- Apple: `APPLE_SERVICE_ID`, `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY`, `APPLE_REDIRECT_URI=https://kinoon.uz/auth/apple/callback`. Apple Developer sozlamalarida ham shu callback URL’ni kiriting. `.p8` kalitining matnini Railway Variables’da `APPLE_PRIVATE_KEY` sifatida saqlash mumkin; uni repoga qo‘shmang.
- Telegram: `TELEGRAM_BOT_USERNAME` va `TELEGRAM_BOT_TOKEN`; BotFather’da `kinoon.uz` domenini botga bog‘lang.

Asosiy domen sifatida `https://kinoon.uz` tanlangan. Skrinshotdagi joriy Railway manzili esa `https://kinoonuz.up.railway.app`; shu manzilda kirishni sinasangiz, Google origin/callback’larini `https://kinoonuz.up.railway.app` va `https://kinoonuz.up.railway.app/auth/google/callback` ga, Apple callback’ini `https://kinoonuz.up.railway.app/auth/apple/callback` ga, BotFather domenini `kinoonuz.up.railway.app` ga sozlang. `GOOGLE_REDIRECT_URI` va `APPLE_REDIRECT_URI` ham aynan sinov qilinayotgan domen bilan bir xil bo‘lishi kerak. `kinoon.uz` da sinasangiz esa yuqoridagi `kinoon.uz` qiymatlarini qo‘llang. Bitta login urinishida sayt, callback va provider sozlamalarida bir xil domenni ishlating.

Provider hisoblaridagi client ID, secret, Apple `.p8` kaliti va bot tokenini sayt egasi o‘z konsollaridan olishi kerak. Bularsiz kirish tugmalari ko‘rinadi, lekin provider login ishlamaydi.

### cPanel/Plesk hostingiga joylash

Bu qadamlar faqat cPanel/Plesk hisobida **Python App/Passenger** mavjud bo‘lsa ishlaydi. Agar cPanel’da bu bo‘lim bo‘lmasa, u tarif Flask ilovasini ishga tushira olmaydi.

1. Loyihani serverdagi ilova papkasiga joylang va Python ilovasini shu papkaga bog‘lang.
2. Startup fayli sifatida `passenger_wsgi.py`, WSGI callable sifatida `application` ni tanlang. Bu fayl production rejimini yoqadi; maxfiy sozlamalar bo‘lmasa ilova ishga tushmaydi.
3. Hosting panelining Python ilova sozlamasida `requirements.txt` dagi bog‘liqliklarni o‘rnating.
4. Paneldagi environment variables/settings bo‘limida `FLASK_SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` ni kiriting. `FLASK_SECRET_KEY` uchun kamida 32 belgili tasodifiy qiymat, admin uchun kuchli alohida login va parol ishlating. Bu qiymatlarni Git'ga yoki chatga yubormang.
5. Domenni ilovaga biriktiring, HTTPS sertifikatini yoqing va ilovani paneldan qayta ishga tushiring.
6. SQLite va ilova yaratadigan JSON fayllari saqlanadigan ilova papkasi Python jarayoni uchun yozishga ruxsatli va doimiy diskda bo‘lishini tekshiring.

Passenger/WSGI orqali deploy qilinganda `npm start` kerak emas: hosting `passenger_wsgi.py` orqali Flask ilovasini ochadi. `npm start` faqat Node.js wrapperi orqali lokal ishga tushirish uchun.

## Google Search Console

Google Search Console'da `https://kinoon.uz/` uchun **URL-prefix** property yarating va **HTML tag** tasdiqlash usulini tanlang. Google ko‘rsatgan meta tagdagi `content` qiymatini server muhitidagi `GOOGLE_SITE_VERIFICATION` ga kiriting, ilovani qayta ishga tushiring va Search Console'da **Verify** tugmasini bosing. Meta tag bosh sahifaning HTML `<head>` qismida ko‘rinadi.

Tasdiqlangandan so‘ng Search Console'dagi **Sitemaps** bo‘limiga `https://kinoon.uz/sitemap.xml` manzilini yuboring. `https://kinoon.uz/robots.txt` sitemap manzilini ham e'lon qiladi.

Telegram yordam botini admin paneldagi **Telegram bot** bo‘limidan sozlang: username, token va ommaviy HTTPS domenini kiriting, saqlang, so‘ng **Botni ishga tushirish** tugmasini bosing. Telegram `https://<domen>/telegram/webhook` manziliga murojaat qiladi; `localhost` ishlamaydi. Foydalanuvchi Profil → Sozlamalar orqali botni bir martalik havola bilan hisobiga bog‘laydi, keyin 7 xonali ID yuborib balans va oxirgi to‘lov holatini tekshiradi.

Foydalanuvchi profili, sevimlilar va ko‘rish tarixi server bazasida saqlanadi va provider tasdiqlagan barqaror hisob identifikatoriga bog‘lanadi. Google Drive yoki iCloud’ga nusxa olinmaydi; browser cookie’si o‘chsa ham o‘sha provider hisobiga qayta kirish ma’lumotlarni tiklaydi. ID/parol bilan yangi hisob yaratish mumkin.

## To‘lovlarni avtomatik tasdiqlash

Bank/provayder serverga `POST /api/payment/webhook` orqali tasdiqlangan tranzaksiyani yuborishi kerak. Izohsiz bog‘lash uchun webhook `order_id` (sayt yaratgan payment ID), `amount`, `provider` va `provider_transaction_id` maydonlarini yuboradi hamda admin sozlamalaridagi `X-ZENVIO-Webhook-Secret` qiymatini header’da jo‘natadi. Buyurtma ID’si serverda foydalanuvchi hisobiga bog‘langan; summa mos kelmasa yoki tranzaksiya takrorlansa hisob yangilanmaydi.

Oddiy karta-kartaga o‘tkazma bankdan webhook va buyurtma ID’sini uzatmasa avtomatik aniqlanmaydi. Anorbank checkout/API hali merchant shartnomasi va texnik hujjatlar asosida sozlanishi kerak; maxfiy kalitlarni kodga yoki chatga yozmang.

Admin panel:
- `http://127.0.0.1:5000/admin`
- Login va parol `ADMIN_USERNAME` hamda `ADMIN_PASSWORD` environment variables orqali belgilanadi. Production hostingda ularni majburiy sozlang.
- TV katalogida bitta kanalni qo‘shish yoki olti tildagi kanallarni ommaviy import qilish mumkin. Import va jonli oqimlar uchun internet kerak.
- Admin paneldan kanal o‘chirilsa, foydalanuvchilar ro‘yxatidan ham o‘chadi.

## Footer va murojaatlar

Footer havolalari alohida ma’lumot panellarini ochadi. Ijtimoiy tarmoqlarni admin panel → **Sozlamalar** bo‘limidagi footer sozlamalarida har qatorda `Platforma | https://havola` shaklida kiriting. Murojaat formasi ism va email yoki telefonni talab qiladi; kelib chiqish joyi, hozirgi yashash joyi va xabar ixtiyoriy. Tug‘ilgan yil so‘ralmaydi.

Murojaatlar SQLite bazasida saqlanadi va admin panel → **Murojaatlar** bo‘limida ko‘rinadi. Keraksiz murojaatni shu yerdan o‘chirish mumkin. Email xabarnomasi uchun SMTP sirlarini kodga yoki admin formasiga yozmang; server jarayoniga muhit o‘zgaruvchilari orqali bering:

- `CONTACT_SMTP_HOST` — SMTP serveri
- `CONTACT_SMTP_PORT` — odatda `587` (yoki SSL uchun `465`)
- `CONTACT_SMTP_USER` va `CONTACT_SMTP_PASSWORD` — SMTP hisob ma’lumotlari
- `CONTACT_EMAIL_FROM` — ixtiyoriy jo‘natuvchi; bo‘sh bo‘lsa SMTP foydalanuvchisi ishlatiladi
- `CONTACT_SMTP_STARTTLS` — STARTTLS uchun `true` (standart holat)
- `CONTACT_SMTP_SSL` — SSL ulanishi uchun `true` (465-portda avtomatik yoqiladi)

Qabul qiluvchi email admin panel sozlamasida saqlanadi. SMTP hali sozlanmagan bo‘lsa ham murojaat admin panelga saqlanadi va foydalanuvchiga email yuborilmagani haqida xabar beriladi.

Gmail uchun hisob paroli emas, Google App Password ishlating. PowerShell’da qiymatlarni o‘rnatib, serverni shu oynadan ishga tushiring; maxfiy qiymatni Git’ga yoki chatga yubormang:

```powershell
$env:CONTACT_SMTP_HOST = "smtp.gmail.com"
$env:CONTACT_SMTP_PORT = "587"
$env:CONTACT_SMTP_USER = "your-account@gmail.com"
$env:CONTACT_SMTP_PASSWORD = "your-app-password"
$env:CONTACT_EMAIL_FROM = "your-account@gmail.com"
$env:CONTACT_SMTP_STARTTLS = "true"
.\.venv\Scripts\python.exe main.py
```

## Rasmiy bepul video katalogi

Admin paneldagi **Rasmiy videolarni qo‘shish** tugmasi `official_youtube_catalog.json` dagi ochiq YouTube videolarini import qiladi. Video fayllar nusxalanmaydi; tomosha YouTube embed orqali amalga oshadi. Katalog faqat tekshirilgan rasmiy nashriyot kanallaridagi hozircha ommaga ochiq videolardan tuzilgan. Manbalar: [Uzbekkino](https://www.youtube.com/channel/UCoZFpq-IbJ70KUzoorS09wQ), [UzbekFilmsHD](https://www.youtube.com/channel/UCZWkcTIGDg5gHyafm2M4Pig), [Mosfilm](https://www.youtube.com/channel/UCm5U4zqpahzyNXBv5ZT51Jw), [FilmRise Movies](https://www.youtube.com/channel/UC8IHAQMuiJdY6ALuhG7iU8Q), [FilmRise True Crime](https://www.youtube.com/channel/UCU4BHh9Dwfd7-I_xTZ5037Q), [Indie Rights](https://www.youtube.com/channel/UCJuyiB0GT9-q92gC_M3XLpg), [Shout! Studios](https://www.youtube.com/channel/UCpHaAKu74UHvcYCi2g_PvBQ), [Qazaqfilm](https://www.youtube.com/channel/UC3JWIAd7Yuanzzfv0WSB84Q), [BKM](https://www.youtube.com/channel/UCoe0QD045tgbTE6bsbRGU5w), [Masha and the Bear](https://www.youtube.com/channel/UCRv76wLBC73jiP7LX4C3l8Q), [Qazaqstan TV](https://www.youtube.com/channel/UCg7YNHS1ld_LBCupWa1I_AQ), [Daha 17](https://www.youtube.com/channel/UC9qIbva82rrHzSM1kI7Cb6g) va [Crunchyroll](https://www.youtube.com/channel/UC6pGDc4bFGD1_36IKv3FnYg).

Til yoki tur bo‘yicha manbada yetarli rasmiy, bepul va embed qilinadigan video bo‘lmasa, katalogda faqat tasdiqlanganlari qoldiriladi; bo‘sh guruhlar soxta yoki ruxsatsiz havolalar bilan to‘ldirilmaydi. Videoning ochiqligi, mintaqaviy mavjudligi va embed ruxsati keyinchalik platforma tomonidan o‘zgartirilishi mumkin.
