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

Google va Apple orqali kirish uchun provider hisobidan olingan qiymatlar kerak. Ularni kodga, Git'ga yoki chatga yozmang. Lokal sozlash:

1. `.env.example` faylidan `.env` nusxa oling.
2. `.env` ichiga provider konsollaridan olingan qiymatlarni kiriting. `.env` Git'ga qo‘shilmaydi.
3. Serverni to‘xtatib qayta ishga tushiring; `.env` qiymatlari faqat server boshlanganda yuklanadi.

### Google orqali kirish

Google Cloud Console'da loyiha yarating, **Google Auth Platform**'da OAuth consent screen'ni sozlang va **Credentials → Create credentials → OAuth client ID → Web application** ni tanlang.

- Authorized JavaScript origin: `http://127.0.0.1:5000`
- Authorized redirect URI: `http://127.0.0.1:5000/auth/google/callback`
- Olingan Client ID va Client Secret'ni `.env` dagi `GOOGLE_CLIENT_ID` va `GOOGLE_CLIENT_SECRET` ga kiriting.
- Consent screen **Testing** holatida bo‘lsa, Google hisobingizni va sinovdan o‘tkazadigan odamlarni **Test users** ga qo‘shing.

Lokal saytni `127.0.0.1` bilan oching. Sayt manzili, Google Console’dagi JavaScript origin va redirect URI, hamda `.env` dagi `GOOGLE_REDIRECT_URI` bir xil hostdan foydalanishi shart. `localhost` va `127.0.0.1` ni aralashtirmang; OAuth callback manzili belgilarigacha aynan mos bo‘lsin.

### Apple orqali kirish

- Apple Sign in uchun Apple Developer a'zoligi, Services ID, Team ID, Key ID va `.p8` private key fayli kerak. Qiymatlarni `.env` dagi `APPLE_*` qatorlariga kiriting. Apple sozlamasida callback URL'ni ham aynan moslang; Apple ko‘pincha ommaviy HTTPS domen talab qiladi.
- ID va parol bilan hisob ochish/kirish provider kalitlarisiz ham ishlaydi.

`FLASK_SECRET_KEY` uchun uzun, taxmin qilib bo‘lmaydigan qiymat kiriting. Maxfiy kalitlarni chatga yubormang.

Deploy qilinganda `FLASK_SECRET_KEY` va Google/Apple `*_REDIRECT_URI` qiymatlarini haqiqiy HTTPS domeningizga moslang.

Apple login uchun ommaviy domen hamda Apple Developer sozlamalari talab qilinishi mumkin. Faqat localhost’da Apple consent jarayonini to‘liq ishlatib bo‘lmaydi.

### Railway deploy va ijtimoiy kirish

`nixpacks.toml` Railway’da `main.py` modulidagi Flask ilovasini Gunicorn bilan ishga tushiradi va production rejimini yoqadi. Railway → loyiha → service → **Variables** bo‘limida quyidagilarni sozlang; qiymatlarni Git’ga yoki chatga kiritmang:

- Majburiy: `FLASK_SECRET_KEY` (kamida 32 belgili tasodifiy qiymat), `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
- Google: Railway Variables’da `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI=https://kinoonuz.uz/auth/google/callback` ni sozlang. Local `.env` esa lokal callback’dan foydalanadi: `http://127.0.0.1:5000/auth/google/callback`. Bitta Google OAuth Web client uchun Authorized JavaScript origins ro‘yxatiga `https://kinoonuz.uz` va `http://127.0.0.1:5000` ni, Authorized redirect URIs ro‘yxatiga `https://kinoonuz.uz/auth/google/callback` va `http://127.0.0.1:5000/auth/google/callback` ni qo‘shing. Har ikkala muhitda ham shu OAuth client’ning Client ID va Client Secret qiymatlari bo‘lishi kerak.
- Apple: `APPLE_SERVICE_ID`, `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY`, `APPLE_REDIRECT_URI=https://kinoonuz.uz/auth/apple/callback`. Apple Developer sozlamalarida ham shu callback URL’ni kiriting. `.p8` kalitining matnini Railway Variables’da `APPLE_PRIVATE_KEY` sifatida saqlash mumkin; uni repoga qo‘shmang.
- Telegram bot funksiyalari (kirish usuli emas): `TELEGRAM_BOT_USERNAME=kinoonuz_bot`, `TELEGRAM_BOT_TOKEN` va `TELEGRAM_WEBHOOK_BASE_URL=https://kinoonuz.uz`; bot havolasi `https://t.me/kinoonuz_bot?start=_tgr_sZzcC200MWFi`. BotFather’da `kinoonuz.uz` domenini botga bog‘lang. Tokenni Railway Variables’da server siri sifatida saqlang; uni Git’ga yoki chatga kiritmang.

Asosiy domen `https://kinoonuz.uz`. Production’da Google va Apple redirect URI’lari hamda Google JavaScript origin aynan shu domen bilan bir xil bo‘lishi kerak; local Google callback alohida `http://127.0.0.1:5000/auth/google/callback` bo‘ladi. Railway manzilida sinasangiz, `GOOGLE_REDIRECT_URI`, `APPLE_REDIRECT_URI`, Google origin/callback va Apple callback’ni o‘sha Railway domeniga moslang. Bitta login urinishida sayt, callback va provider sozlamalarida bir xil domenni ishlating.

Provider hisoblaridagi client ID, secret, Apple `.p8` kaliti va bot tokenini sayt egasi o‘z konsollaridan olishi kerak. Bularsiz kirish tugmalari ko‘rinadi, lekin provider login ishlamaydi.

Railway’da `APP_ENV=production` qilib, `DATABASE_URL` ga PostgreSQL service’ining ulanish URL’ini kiriting (service Variables). Kino/anime nomlari, tavsiflari, video manzillari, foydalanuvchi va admin sozlamalari PostgreSQL’da saqlanadi. Ishlab chiqish muhitida `DATABASE_URL` bo‘lmasa SQLite fallback ishlaydi; production’da PostgreSQL talab qilinadi. Railway service healthcheck path’ini `/health` qilib sozlang; endpoint PostgreSQL ulanishini tekshiradi va nosoz bo‘lsa `503` qaytaradi. GitHub’ga push faqat kodni deploy qiladi, baza yoki yuklangan media fayllarni saqlab bermaydi. Railway’da deploy/restart’dan keyin ular qolishi uchun PostgreSQL va R2’ni sozlang; lokal SQLite yoki serverning vaqtinchalik diskiga yozilgan ma’lumotlar yo‘qolishi mumkin.

Video va rasm fayllari Cloudflare R2’da, ularning ommaviy CDN URL’lari PostgreSQL’da saqlanadi. Anime, qism va boshqa katalog metama’lumotlari hamda R2/Bunny video URL’lari uchun PostgreSQL yagona asosiy manba hisoblanadi. Admin panelda MP4, WebM, MOV, MKV va TS videolari 5 GB gacha avval R2’ga yuklanadi; posterlar 10 MB gacha. Profil avatari va to‘lov rasmlari ham R2’da saqlanadi. Video R2’da tasdiqlangach, admin so‘rovini kutdirmasdan doimiy `video_sync_jobs` navbatiga qo‘shiladi; worker R2’dan Bunny Stream’ga oqimli uzatadi, transkodlashni tekshiradi va tugagach Bunny embed URL’ini ijro manzili, R2 URL’ini zaxira manzili qilib PostgreSQL’da saqlaydi. Admin → Barcha videolar bo‘limida navbat, uzatish, transkodlash va xatolik holati ko‘rinadi; muvaffaqiyatsiz vazifani shu yerdan qayta yuborish mumkin. Bunny sozlanmagan yoki vaqtincha ishlamasa, R2’dagi video va navbat saqlanib qoladi. Bunny uchun Railway Variables’da `BUNNY_LIBRARY_ID` va `BUNNY_API_KEY` ni sozlang; API kalitida video yaratish, fayl yuklash va qayta ishlash holatini tekshirish huquqi bo‘lishi kerak. R2’da saqlangan MP4/WebM bevosita ijro etilishi uchun MP4 H.264/AAC, WebM VP8/VP9 va Opus kabi brauzer qo‘llaydigan kodeklar zarur; Bunny qolgan formatlarni transkodlaydi. `.env.example` dagi `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` va `R2_PUBLIC_URL` qiymatlarini R2 dashboard’dan oling. `R2_PUBLIC_URL` uchun public `r2.dev` manzili yoki HTTPS custom domain ishlating — S3 API endpoint emas. R2 bucket CORS sozlamasida sayt domeniga `PUT` metodi va `Content-Type` headeriga ruxsat bering. Masalan, `AllowedOrigins` ichiga `https://kinoonuz.uz`, `AllowedMethods` ichiga `PUT`, `AllowedHeaders` ichiga `Content-Type` qo‘shing (sayt `www` bilan ham ishlatilsa, uning origin’ini ham kiriting). Mahalliy video URL’i `/media/...` ko‘rinishida PostgreSQL/SQLite’da saqlanadi. PostgreSQL bilan lokal diskka yozsangiz, Railway Volume kabi doimiy diskni `MEDIA_UPLOAD_DIR` ga ulang; ephemeral diskdagi fayllar deploy/restart’dan keyin yo‘qolishi mumkin. R2 public domain’dagi fayllarni ommaviy media deb hisoblang; maxfiy fayl yuklamang.

Yangi R2 media yuklamalariga `Cache-Control: public, max-age=31536000, immutable` o‘rnatiladi. Oldindan yuklangan R2 obyektlarida bu metadata bo‘lmasa, ularni qayta yuklang yoki Cloudflare’da mos cache rule qo‘llang.

PostgreSQL bo‘sh bo‘lsa, ilova ilk ishga tushganda mavjud SQLite ma’lumotlarini va topilgan lokal media fayllarini bir marta PostgreSQL/R2’ga ko‘chiradi. Katta videolar sababli bu jarayon uzoq davom etishi mumkin va R2 hamda PostgreSQL sozlamalari tayyor bo‘lishi kerak. PostgreSQL’da oldindan ilova ma’lumotlari bo‘lsa, SQLite import qilinmaydi. Eski bazada ko‘rsatilgan, lekin kompyuterda topilmagan media fayllari avtomatik ko‘chmaydi; ularni Admin → Sozlamalar → **Eski rasm va videolarni serverga tiklash** orqali qayta yuklash mumkin.

### cPanel/Plesk hostingiga joylash

Bu qadamlar faqat cPanel/Plesk hisobida **Python App/Passenger** mavjud bo‘lsa ishlaydi. Agar cPanel’da bu bo‘lim bo‘lmasa, u tarif Flask ilovasini ishga tushira olmaydi.

1. Loyihani serverdagi ilova papkasiga joylang va Python ilovasini shu papkaga bog‘lang.
2. Startup fayli sifatida `passenger_wsgi.py`, WSGI callable sifatida `application` ni tanlang. Bu fayl production rejimini yoqadi; maxfiy sozlamalar bo‘lmasa ilova ishga tushmaydi.
3. Hosting panelining Python ilova sozlamasida `requirements.txt` dagi bog‘liqliklarni o‘rnating.
4. Paneldagi environment variables/settings bo‘limida `FLASK_SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `DATABASE_URL` va R2 sozlamalarini kiriting. `FLASK_SECRET_KEY` uchun kamida 32 belgili tasodifiy qiymat, admin uchun kuchli alohida login/parol va R2 bucket uchun object read/write huquqli API token ishlating. Bu qiymatlarni Git'ga yoki chatga yubormang.
5. Domenni ilovaga biriktiring, HTTPS sertifikatini yoqing va ilovani paneldan qayta ishga tushiring.
6. Production’da ilova PostgreSQL va R2’dan foydalanadi; lokal SQLite fallback kerak bo‘lsa, ilova papkasi Python jarayoni uchun yozishga ruxsatli bo‘lishi kerak.

Passenger/WSGI orqali deploy qilinganda `npm start` kerak emas: hosting `passenger_wsgi.py` orqali Flask ilovasini ochadi. `npm start` faqat Node.js wrapperi orqali lokal ishga tushirish uchun.

## Google Search Console

Google Search Console'da `https://kinoonuz.uz/` uchun **URL-prefix** property yarating va **HTML tag** tasdiqlash usulini tanlang. Google ko‘rsatgan meta tagdagi `content` qiymatini server muhitidagi `GOOGLE_SITE_VERIFICATION` ga kiriting, ilovani qayta ishga tushiring va Search Console'da **Verify** tugmasini bosing. Meta tag bosh sahifaning HTML `<head>` qismida ko‘rinadi.

Tasdiqlangandan so‘ng Search Console'dagi **Sitemaps** bo‘limiga `https://kinoonuz.uz/sitemap.xml` manzilini yuboring. `https://kinoonuz.uz/robots.txt` sitemap manzilini ham e'lon qiladi.

Telegram botni ulash uchun `.env` dagi `TELEGRAM_BOT_USERNAME` va `TELEGRAM_BOT_TOKEN` qiymatlarini kiriting; `TELEGRAM_WEBHOOK_BASE_URL` ommaviy HTTPS domeni bo‘lishi kerak (kiritilmasa `https://kinoonuz.uz` ishlatiladi). Serverni qayta ishga tushirgach, admin paneldagi **Telegram bot** bo‘limida bot havolasi va webhook domenini tekshirib, **Botni ishga tushirish** tugmasini bosing. Bot javob bera boshlagach, unga `/myid` yuboring, olingan ID’ni admin paneldagi **Admin Telegram ID’lari** maydoniga kiriting va saqlang. Telegram `https://<domen>/telegram/webhook` manziliga murojaat qiladi; `localhost` ishlamaydi. Admin menyusiga `/admin` orqali kiring. U yerdan anime qo‘shish/tahrirlash/o‘chirish, anime yoki serialga qism qo‘shish, video URL yangilash, foydalanuvchi va statistika ko‘rish, xatolarni ko‘rish/yechildi deb belgilash, izohlarni ko‘rish va Telegram’ini sayt hisobiga ulagan foydalanuvchilarga xabar yuborish mumkin. Menyudagi ko‘rsatmalarda buyruq formatlari beriladi. Admin ID’lari bo‘sh qoldirilsa, botning boshqaruv amallari hech kimga ochilmaydi. Oddiy foydalanuvchi Profil → Sozlamalar orqali botni bir martalik havola bilan hisobiga bog‘laydi, keyin 7 xonali ID yuborib balans va oxirgi to‘lov holatini tekshiradi.

Bir nechta Telegram botni ulash uchun admin panel → **Telegram botlar** bo‘limida har bir bot uchun username, BotFather tokeni, admin Telegram ID’lari va HTTPS domenini kiriting; saqlagach o‘sha botning **Botni ulash** tugmasini bosing. Tokenlar interfeysda qayta ko‘rsatilmaydi, admin ID’lari har bir botga alohida qo‘llanadi, yashil nuqta webhook faol ekanini bildiradi. Tokenni Git’ga yoki chatga qo‘shmang. Eski bitta-bot konfiguratsiyasi ro‘yxatga avtomatik ko‘chiriladi.

Video sahifasidagi **Telegram bot orqali yuklash** havolasi `/start <video-id>` payload yuboradi. Sozlangan webhook faol kontent yoki qism ID’sini tekshiradi va yuklab olish tugmasini qaytaradi; lokal/R2 fayllar saytning `/download-video/...` endpointi orqali beriladi.

Foydalanuvchi profili, sevimlilar va ko‘rish tarixi server bazasida saqlanadi va provider tasdiqlagan barqaror hisob identifikatoriga bog‘lanadi. Google Drive yoki iCloud’ga nusxa olinmaydi; browser cookie’si o‘chsa ham o‘sha provider hisobiga qayta kirish ma’lumotlarni tiklaydi. ID/parol bilan yangi hisob yaratish mumkin.

## To‘lovlarni avtomatik tasdiqlash

Bank/provayder serverga `POST /api/payment/webhook` orqali tasdiqlangan tranzaksiyani yuborishi kerak. Izohsiz bog‘lash uchun webhook `order_id` (sayt yaratgan payment ID), `amount`, `provider` va `provider_transaction_id` maydonlarini yuboradi hamda admin sozlamalaridagi `X-ZENVIO-Webhook-Secret` qiymatini header’da jo‘natadi. Buyurtma ID’si serverda foydalanuvchi hisobiga bog‘langan; summa mos kelmasa yoki tranzaksiya takrorlansa hisob yangilanmaydi.

Oddiy karta-kartaga o‘tkazma bankdan webhook va buyurtma ID’sini uzatmasa avtomatik aniqlanmaydi. Anorbank checkout/API hali merchant shartnomasi va texnik hujjatlar asosida sozlanishi kerak; maxfiy kalitlarni kodga yoki chatga yozmang.

Admin panel:
- `http://127.0.0.1:5000/admin`
- Login va parol `ADMIN_USERNAME` hamda `ADMIN_PASSWORD` environment variables orqali belgilanadi. Production hostingda ularni majburiy sozlang.
- Kontent, foydalanuvchilar, to‘lovlar, Shorts va katalog sozlamalarini admin paneldan boshqaring. Jonli TV kanallari va ularni import qilish bo‘limi olib tashlangan.
- Anime qo‘shishda video fayl yuklash o‘rniga o‘z serveringizdagi to‘g‘ridan-to‘g‘ri MP4 yoki M3U8 URL manzilini kiriting; anime qismlari uchun ham qism formasidagi URL maydonidan foydalaning. M3U8 oqimi uchun video serverida saytingizga CORS ruxsati yoqilgan bo‘lishi kerak.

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

MP4/WebM uchun brauzerdan R2’ga bevosita yuklash xato bersa, fayl Bunny’ga yuborilib tayyor bo‘lmagan embed chiqarilmaydi; ilova serveri orqali R2’ga zaxira yuklash va saqlash uriniladi. Buning uchun ishlab chiqarish muhitida R2 hamda PostgreSQL sozlangan bo‘lishi shart. R2’da saqlangan MP4/WebM sahifa yangilangandan keyin ham ijro etiladi; avval Bunny’da `Video is processing` bo‘lib qolgan eski videolarni Admin paneldan qayta yuklash kerak.

Yangi kontent foydalanuvchi sahifasida avtomatik reload qilinmaydi: admin saqlagach, foydalanuvchi sahifani o‘zi yangilaganda yangi kontent ko‘rinadi. Serial/anime qism ro‘yxati kontent oynasi ochilganda API’dan yangidan olinadi. Videoni ochish yoki qismni tanlash uni avtomatik ijro etmaydi; foydalanuvchi pleerdagi ▶ tugmasi bilan o‘zi boshlaydi. Qismning asosiy video manzili bo‘lmasa, saqlangan zaxira R2 URL’i ishlatiladi; videosiz qism yashirilmaydi, ijro uchun video kerakligi ko‘rsatiladi.

## Rasmiy bepul video katalogi

Admin paneldagi **Rasmiy videolarni qo‘shish** tugmasi `official_youtube_catalog.json` dagi ochiq YouTube videolarini import qiladi. Video fayllar nusxalanmaydi; tomosha YouTube embed orqali amalga oshadi. Katalog faqat tekshirilgan rasmiy nashriyot kanallaridagi hozircha ommaga ochiq videolardan tuzilgan. Manbalar: [Uzbekkino](https://www.youtube.com/channel/UCoZFpq-IbJ70KUzoorS09wQ), [UzbekFilmsHD](https://www.youtube.com/channel/UCZWkcTIGDg5gHyafm2M4Pig), [Mosfilm](https://www.youtube.com/channel/UCm5U4zqpahzyNXBv5ZT51Jw), [FilmRise Movies](https://www.youtube.com/channel/UC8IHAQMuiJdY6ALuhG7iU8Q), [FilmRise True Crime](https://www.youtube.com/channel/UCU4BHh9Dwfd7-I_xTZ5037Q), [Indie Rights](https://www.youtube.com/channel/UCJuyiB0GT9-q92gC_M3XLpg), [Shout! Studios](https://www.youtube.com/channel/UCpHaAKu74UHvcYCi2g_PvBQ), [Qazaqfilm](https://www.youtube.com/channel/UC3JWIAd7Yuanzzfv0WSB84Q), [BKM](https://www.youtube.com/channel/UCoe0QD045tgbTE6bsbRGU5w), [Masha and the Bear](https://www.youtube.com/channel/UCRv76wLBC73jiP7LX4C3l8Q), [Qazaqstan TV](https://www.youtube.com/channel/UCg7YNHS1ld_LBCupWa1I_AQ), [Daha 17](https://www.youtube.com/channel/UC9qIbva82rrHzSM1kI7Cb6g) va [Crunchyroll](https://www.youtube.com/channel/UC6pGDc4bFGD1_36IKv3FnYg).

Til yoki tur bo‘yicha manbada yetarli rasmiy, bepul va embed qilinadigan video bo‘lmasa, katalogda faqat tasdiqlanganlari qoldiriladi; bo‘sh guruhlar soxta yoki ruxsatsiz havolalar bilan to‘ldirilmaydi. Videoning ochiqligi, mintaqaviy mavjudligi va embed ruxsati keyinchalik platforma tomonidan o‘zgartirilishi mumkin.
