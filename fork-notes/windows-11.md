# Freefall forkini Windows 11'da yig'ish va sinash

Bu fayl faqat bizning fork uchun (`khalmurad/freefall`, `tinyasr-uzbek` branch'i). Asl repoga
(`walidboulanouar/freefall`) PR ochilganda bu fayl kiritilmaydi.

Yozilgan sana: 2027-01-02. Mac'da (M1, macOS 26) hammasi sinalgan. Windows'da (Windows 11 Pro,
build 26300) 2027-01-02 da **1-7 qadamlar sinaldi**, natijalar fayl oxiridagi jadvalda.
Kalit qo'yilgach `freefall doctor --ping` va 10-qadamning sinov sahifasidagi qismi (Jev bilan
dry run va `--live`) ham o'tdi. **8-9 qadamlar (haqiqiy o'yinlar) Windows'da hali sinalmagan.**

## Windows'dagi Claude uchun qoidalar

Bu faylni o'qiyotgan Claude shu qoidalarga amal qiladi:

1. Egasi bilan o'zbek tilida (lotin) gaplash. Hujjatlarda uzun chiziq ishlatma, oddiy "-" yoz.
2. Faqat o'z forkimizda ishla: `origin` = `https://github.com/khalmurad/freefall`, branch
   `tinyasr-uzbek`. Tuzatishlarni shu branch'ga commit va push qil. GitHub hisobi: `khalmurad`.
3. Asl repoga PR ochma va unga push qilma. PR vaqtini egasi o'zi aytadi.
4. API kalitni chatda so'rama, faylga, repoga, commit'ga yozma. Kalitni egasi o'zi Windows
   muhit o'zgaruvchisiga qo'yadi (4-qadam). Login va parol kiritishni ham egasi o'zi qiladi.
5. Har qadamda ruxsat so'rama. Faqat to'lov, login va qaytarib bo'lmaydigan ishlar oldidan so'ra.
6. Nimadir ishlamasa: sababini top, kodni tuzat, test qo'sh, shu qismning testlarini ishga
   tushir, commit va push qil. Keyin shu fayl oxiridagi "Sinov natijalari" jadvalini to'ldir.
7. Sinalmagan narsani "ishlaydi" deb yozma. Nima sinalgan, nima sinalmaganini aniq ayt.

## Nima Windows'da ishlashi kerak, nima yo'q

| Qism | Windows'da holati |
|---|---|
| O'yin rejimi (`freefall play`) | Python'da yozilgan, Windows yo'li bor (`SendInput`, `mss`, oyna o'lchami `GetClientRect`). Sinalmagan. Asosiy maqsad shu. |
| tinyasr o'zbek nutq modeli | Sinaldi, ishlaydi: `tinyasr.dll` yig'ildi, model yuklandi, o'zbekcha audio to'g'ri tanildi (7-qadam). |
| Ovoz bilan vazifa (`freefall run --voice --stt tinyasr:uz`) | Qisman sinaldi: `--voice-file` bilan fayl -> VAD -> tinyasr zanjiri Windows'da ishlaydi. Buyruq aytilgan yozuv bilan va mikrofon (`--voice`) bilan sinalmagan. |
| "brauzerni och" kabi standart dastur (`default_apps.py`) | Qisman sinaldi: `AssocQueryStringW` nom qaytaradi (brauzer, musiqa, video, rasm, pdf, matn, hujjat, jadval). `mail`, `calendar`, `maps` uchun shu kompyuterda hech narsa qaytmadi. Qaytgan nom bilan dasturni ochish sinalmagan. |
| O'zbekcha tezkor buyruqlar, ovoz bilan "o'yinni o'yna" | Faqat miya sessiyasi (`freefall serve`) ichida ishlaydi. Windows mijozi (`freefall-windows`) faqat matn oladi va Drive rejimini rad etadi, shuning uchun Windows'da hozircha foydasiz. |
| Mac'dagi menyu ilovasi | Windows'da yo'q. Windows'da hammasi terminal orqali. |

Xulosa: Windows'da birinchi ish `freefall play` ni terminaldan ishlatish. Miya (`serve`) va
`freefall-windows` mijozi buning uchun kerak emas.

## 1-qadam. Kerakli dasturlar

PowerShell'da (oddiy, administrator emas):

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id Rustlang.Rustup -e
winget install --id GitHub.cli -e
```

Rust Windows'da C++ linker'ni talab qiladi: "Visual Studio Build Tools" ni o'rnatib, ichidan
**Desktop development with C++** ni belgilang:

```powershell
winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--add Microsoft.VisualStudio.Workload.VCTools --includeRecommended --passive"
```

Kompyuterda Visual Studio 2022 (Community ham bo'ladi) C++ qismi bilan o'rnatilgan bo'lsa, Build
Tools kerak emas: sinov kompyuterida shunday edi va `cargo` shu bilan yig'di.

Paket nomi topilmasa `winget search "Build Tools"` bilan hozirgi nomini toping. O'rnatgandan
keyin terminalni yopib, yangisini oching (PATH yangilanadi). Tekshiruv:

```powershell
git --version; py -3.12 --version; cargo --version
```

Python 3.12 tanlangan: asl loyihaning CI'si Windows testlarini shu versiyada yuritadi.

## 2-qadam. Forkni klonlash

Yo'l qisqa bo'lsin. Uzun yo'lda Rust linker `LNK1104` xatosini beradi (260 belgi chegarasi).

```powershell
git clone -b tinyasr-uzbek https://github.com/khalmurad/freefall.git C:\ff
cd C:\ff
git log --oneline -1
```

Push qilish uchun egasi bir marta o'zi kiradi: `gh auth login` (hisob: `khalmurad`).

## 3-qadam. Python muhiti

`Makefile` Windows'da ishlamaydi (`.venv/bin` ga bog'langan), buyruqlar to'g'ridan-to'g'ri
beriladi:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --disable-pip-version-check -e ".[dev,voice]"
.venv\Scripts\freefall --help
```

Keyingi qadamlarda `freefall` deganda `.venv\Scripts\freefall` nazarda tutiladi. Qulaylik
uchun: `.venv\Scripts\Activate.ps1`.

## 4-qadam. OpenRouter kaliti (egasi o'zi qo'yadi)

Kalit faylga yozilmaydi, Windows foydalanuvchi muhit o'zgaruvchisida turadi:

1. Start menyusida "environment" deb yozing, **Edit environment variables for your account**
   ni oching.
2. **New** tugmasi. Variable name: `OPENROUTER_API_KEY`. Variable value: OpenRouter kaliti.
3. OK, keyin terminalni yopib yangisini oching.

Rejalashtiruvchi (Haiku) ham, tezkor qaror modeli (Jev) ham shu bitta kalit bilan ishlaydi.
Mac'dagi kalit Keychain'da, uni ko'chirib bo'lmaydi: OpenRouter saytidan Windows uchun alohida
kalit yaratgan ma'qul (`https://openrouter.ai/keys`), kerak bo'lsa keyin alohida o'chiriladi.

## 5-qadam. Sozlama fayli

`%USERPROFILE%\.config\freefall\config.toml` (papka yo'q bo'lsa yarating). Ichida kalit yo'q:

```toml
decider = "jev:openrouter:typesafe/jev-1.14"
gate_profile = "floor"
provider = "openrouter:anthropic/claude-haiku-5.5"
```

`gate_profile = "floor"`: faqat yuborish, o'chirish, xarid, to'lov va parol oldidan so'raydi.

## 6-qadam. Tekshiruv

```powershell
freefall doctor
freefall doctor --ping
```

`--ping` har bir modelga kichik so'rov yuboradi (bir necha tiyinlik xarajat). Keyin biz qo'shgan
qismning testlari:

```powershell
.venv\Scripts\python -m pytest -p no:cacheprovider tests/test_play.py tests/test_instant_uz.py tests/test_tinyasr.py tests/test_uzbek_requests.py
```

Mac'da bular o'tgan (82 + 64 + qolganlari). Windows'da ham o'tdi (210 o'tdi, 1 tasi o'tkazib
yuborildi: u `FREEFALL_TINYASR_TEST_MODELS` o'zgaruvchisini so'raydi). Hammasi o'tgach, to'liq
suite bir marta:

```powershell
.venv\Scripts\python -m pytest -p no:cacheprovider
```

To'liq suite sinov kompyuterida taxminan 47 daqiqa ketadi, 228 test o'tkazib yuboriladi
(POSIX, macOS va Linux'ga xos testlar). Windows'da topilgan ikki narsa:

- **Git Bash'dagi grep.** Ba'zi testlar Mac buyruqlarini Git Bash'da yuritadi. Git for Windows
  2.46 ichidagi `grep` (GNU grep 3.0) UTF-8 bo'lmagan lokalda `-iF` bilan qulaydi (chiqish kodi
  134, papkada `grep.exe.stackdump` qoladi). Test endi Windows'da `LC_ALL=C.UTF-8` beradi.
- **Store aliasi.** Build 26300 qo'lda yasalgan "execution alias" faylini umuman ochmaydi (xato
  1920, hatto o'chirishga ham). Windows'ning o'zi yaratgan aliaslar (`winget.exe` kabi) ochiladi.
  Test endi shunday build'da o'tkazib yuboriladi, o'rniga haqiqiy aliaslarni o'qiydigan test
  qo'shildi. Bunday fayl qolib ketsa: ustiga oddiy faylni `os.replace` bilan ko'chirib, keyin
  o'chiriladi.

## 7-qadam. tinyasr (o'zbek nutqi)

```powershell
.venv\Scripts\python scripts\build_tinyasr.py
freefall speech-model install tinyasr:uz
```

Birinchisi `tinyasr.dll` ni yig'ib `%USERPROFILE%\.freefall\models\tinyasr\` ga qo'yadi (git va
cargo kerak, bir daqiqadan kam; sinov kompyuterida 26 soniya). Ikkinchisi o'zbek modelini
yuklaydi (taxminan 35 MB).

Sinov: 16 kHz mono 16-bit WAV faylga o'zbekcha **buyruq** yozib oling (masalan "brauzerni och")
va:

```powershell
freefall run --voice-file C:\ff\sinov.wav --stt tinyasr:uz
```

Buyruq shakli to'g'ri (Windows'da sinaldi). Kalit hali qo'yilmagan bo'lsa, model chaqirmasdan
sinash mumkin: oxiriga `--provider fake:demo --decider local` qo'shing. Windows'dagi
sinovda buyruq emas, avtomobil e'loni o'qilgan yozuv ishlatildi va dastur "no utterance
addressed to the agent" deb to'xtadi (chiqish kodi 1). Bu holatda tanilgan matn ekranga
chiqmaydi, shuning uchun tanishning o'zi alohida, `freefall.audio.tinyasr.TinyTranscription`
ni to'g'ridan-to'g'ri chaqirib tekshirildi (matn to'g'ri chiqdi). Buyruq aytilgan yozuv bilan
bu yo'l oxirigacha hali sinalmagan.
Mikrofon bilan: `freefall run --voice --stt tinyasr:uz` (dry run, hech narsa bosilmaydi).
Mac'da M1'da bitta gap 60-250 ms da tanilgan. Windows'da 7,9 soniyalik yozuv taxminan 160 ms
da tanildi, model 166 ms da yuklandi.

`tinyasr:uz` oddiy lotin yozuvida beradi (o', g', sh, ch). 2026 alifbosi kerak bo'lsa
`tinyasr:uz-2026` (ö, ğ, ş, ç).

## 8-qadam. O'yin rejimi: avval oddiy o'yinda

Avval brauzerdagi oddiy o'yinda sinang (Mac'da YouTube Playables'dagi "Claw Master" da
sinalgan). O'yin oynasi oldinda turishi kerak: buyruqdan keyin 4 soniya sanaydi, shu vaqtda
o'yin oynasini bosib oldinga chiqaring.

```powershell
freefall play --auto --save C:\ff\oyin.toml
```

Bu **dry run**: rejalashtiruvchi o'yinga bir marta qaraydi, profil yozadi va tanlovlarini
chop etadi, hech narsa bosilmaydi. Profil to'g'ri ko'rinsa, rostdan o'ynatish:

```powershell
freefall play --profile C:\ff\oyin.toml --live --seconds 60
```

- To'xtatish: **Esc ni ikki marta** (1 soniya ichida). Boshqa oyna oldinga chiqsa ham to'xtab turadi.
- `--seconds 0`: o'yin tugaguncha yoki egasi to'xtatguncha o'ynaydi.
- `--save-frames C:\ff\kadrlar`: model ko'rgan har bir kadrni saqlaydi. Profilni sozlashda va
  "ekran qora chiqyaptimi" degan savolga javob topishda shu kerak.

Profil qo'lda ham yoziladi (avtomatik profil ko'pincha taxmin qiladi, Mac'da ham qo'lda
to'g'rilashga to'g'ri kelgan):

```toml
goal = "Bir gapda maqsad."
hint = "Qachon qaysi harakatni tanlash kerakligi haqida maslahat."
interval_ms = 500
area = [0, 0, 1000, 1000]

[actions]
left = "press left"
right = "press right"
fire = "press space"
select_base = "click 120 850"
drag_box = "move 300 300; hold mouse; wait 80; move 600 600; wait 200; release mouse"
```

Qoidalar (kodda qat'iy):

- Koordinatalar o'yin maydoni ustidagi 0..1000 to'rida.
- Ruxsat etilgan so'zlar: `press`, `hold`, `release`, `click`, `double`, `drag`, `move`, `wait`.
- Ctrl, Alt va Windows tugmasi bilan birikmalar **taqiqlangan**. Yagona istisno: Ctrl+raqam
  (`press ctrl+1`), o'yindagi qo'shin guruhlari uchun.
- Ko'pi bilan 12 ta harakat, har birida ko'pi bilan 6 qator, bitta harakat 1,5 soniyadan oshmaydi.
- `wait` (hech narsa qilmaslik) doim bor.

## 9-qadam. Red Alert, Generals, Warcraft

Bu qism taxmin, sinov bilan tasdiqlanishi kerak:

1. **Oyna rejimi.** O'yinni windowed yoki borderless rejimda oching. To'liq ekran (exclusive
   fullscreen) rejimda `mss` qora kadr olishi mumkin. Tekshirish: `--save-frames` bilan dry run
   qilib, saqlangan kadrlarni oching.
2. **Administrator.** O'yin administrator sifatida ishlasa, oddiy terminaldan yuborilgan tugmalar
   unga yetmaydi (Windows UIPI; kod shunda "the target window may be elevated" deydi) va Esc
   ikki marta ham ishlamasligi mumkin. Yechim: o'yinni oddiy foydalanuvchi sifatida oching yoki
   terminalni ham administrator sifatida oching.
3. **Tugmalar.** Tugmalar `SendInput` orqali virtual kod va skan-kod bilan yuboriladi. Ba'zi
   eski o'yinlar klaviaturani boshqacha o'qiydi. Tekshirish: bitta `press` harakatli profil bilan
   `--live` da o'yin javob beryaptimi qarang.
4. **Esc.** Esc ikki marta o'yin rejimini to'xtatadi, lekin o'yinning o'zi ham Esc ni ko'radi
   (menyu ochilishi mumkin).
5. **Kadr o'lchami.** Jev juda yupqa kadrni rad etadi. Kod kadrni o'zi moslaydi (qisqa tomoni
   kamida 288, nisbati 2:1 dan oshmaydi; Jev qisqa tomoni 280 dan kichik kadrni rad etadi). RTS uchun `--max-edge 1024` aniqroq, lekin sekinroq
   va qimmatroq (1024x619 kadr: 2235 token, taxminan $0.0000939 bitta qaror).

## 10-qadam. Nuqtani model o'zi tanlaydi (Warcraft, Dota)

2027-01-02 da qo'shildi, Mac'da sinalgan (Windows'da qisman: pastdagi "Windows'dagi sinov"). Profilda nuqta o'rniga `@`
yoziladi, model har qarorda uni o'zi tanlaydi:

```toml
grid = [16, 10]

[actions]
attack = "click @ right"
move = "click @ right"
spell = "press q; click @"
select = "drag @-120,-120 @+120,+120"
group = "press ctrl+1"

[aim]
attack = "the nearest enemy unit"
move = "a safe place near your own units"
```

Qanday ishlaydi:

- Model ko'radigan har bir kadr ustiga to'r chiziladi: tepada ustun harflari (a, b, c...),
  chapda qator raqamlari (1, 2, 3...). Model katakni aytadi (masalan `k7`). Chiqishda
  `attack@k7` ko'rinadi.
- Nuqta katakning aynan o'rtasi emas: Jev har bir katak uchun ehtimollik ham qaytaradi, nishon
  ikki katak chegarasida tursa javobini ikkalasiga bo'ladi. Shuning uchun nuqta tanlangan katak
  va uning atrofidagi 8 ta katak o'rtalarining ehtimollik bo'yicha o'rtachasi (`play.aim_point`).
- Harakat va katak **bitta so'rovda** so'raladi, ikkinchi so'rov yo'q.
- `[aim]` har bir harakat nimaga qaratilishini aytadi. Ko'pi bilan 3 xil nishon, bir nechta
  harakat bitta nishonni ishlatishi mumkin.
- `click @ right`: o'ng tugma. `@-120,-120`: nuqtadan 0..1000 to'rida shuncha surilgan joy
  (ramka bilan ajratish uchun). To'r ko'pi bilan 240 katak (Jev 260 variantni rad etadi).
- Tugma yoki karta kabi joyi o'zgarmaydigan narsalar avvalgidek `click X Y` bilan yoziladi.

**Mac'dagi o'lchov** (bitta sinov sahifasi, 1440 px kenglikdagi oyna, katak 90 x 73 px, nishon
56 px doira). Uch yurish, jami 98 ta nishonli qaror:

| Yurish | Qarorlar | O'rtacha xato | Aynan o'z katagi | 45 px ichida |
|---|---|---|---|---|
| dry run | 35 | 30 px | 26 | 23 |
| `--live`, chap tugma | 20 | 59 px | 9 | 8 |
| `--live`, o'ng tugma | 43 | 49 px | 20 | 21 |

- Model hech qachon bir katakdan ortiq adashmadi (eng katta xato 113 px). Adashganda qo'shni
  katakni, ko'pincha yon ustunni aytadi. Turgan kadrda xato takrorlanadi: nishon joyidan
  siljimaguncha o'sha katakni aytaveradi.
- `--live` da bosish yo'li to'g'ri ishladi: har bir `attack` sahifaga bitta bosish bo'lib yetdi
  (63 tadan 63 tasi), chap va o'ng tugma to'g'ri, nuqta aytilgan katakning o'rtasiga tushdi.
  Nishon joyida turgan 47 ta bosishdan 22 tasi tegdi. Qolgan 16 ta bosish kechikkan: kadr bilan
  bosish orasida (taxminan 0,6 soniya) nishon ko'chib ulgurgan.
- Ramka (`drag @-60,-60 @+60,+60`) va `press ctrl+1` ham `--live` da sinaldi: ramka o'lchami
  to'g'ri (172 x 88 px), sahifa Ctrl bosilgan holda "1" ni oldi.
- Qaror vaqti o'rtacha 492-564 ms (nishonsiz 451 ms edi). Bir marta birinchi qaror 13,7 soniya
  kutdi (sovuq start), keyingilari 1,5 soniyadan oshmadi.
- 20x12 to'r aniqroq chiqmadi (o'rtacha 36 px).

**Ehtimollik bo'yicha nuqta (2027-01-02, yuqoridagi jadvaldan keyin qo'shildi).** Qo'shimcha
so'rovsiz aniqlik oshdi. 80 ta chizilgan sahnada 45 px ichiga tushgan nuqtalar 60 tadan 69 taga
chiqdi (o'rtacha xato 33 px dan 27 px ga). Mac'da `--live`, o'ng tugma, 45 soniya: 68 bosishdan
tegishlar 21 tadan 33 taga chiqdi (nishon joyida turgan 50 bosishdan 33 tasi, avval 51 tadan 21).
Kadrni kattalashtirish (`--max-edge 768` yoki `1024`) aniqlikni oshirmadi, 20x12 to'r ham.
Windows'da `git pull` dan keyin aim-test'ni qayta o'lchang.

Xulosa: "o'sha tomonga hujum qil", "shu yerga yur" uchun yetarli. Bitta kichik birlikni aynan
ustiga bosish (o'ng tugma bilan hujum, nishonli qobiliyat) taxminan ikki martadan birida tegadi.
Shuning uchun strategiya o'yinida hujumni `press a; click @` (attack-move: o'sha joyga borib
yo'ldagi dushmanni uradi) deb yozing, `click @ right` ni esa yurish uchun qoldiring.

**Avval sinov sahifasida tekshiring.** `fork-notes\aim-test.html` ni brauzerda oching (qizil
doira har 2,5 soniyada joyini o'zgartiradi, ustiga bosilsa "hits" oshadi) va:

```powershell
freefall play --profile C:\ff\fork-notes\aim-test.toml --seconds 30 --save-frames C:\ff\kadrlar
freefall play --profile C:\ff\fork-notes\aim-test.toml --seconds 30 --live
```

Birinchisi dry run (`attack@k7` qatorlari chiqadi, saqlangan kadrlarda to'r ko'rinishi kerak).
Ikkinchisi rostdan bosadi: "hits" soni oshsa, Windows'da ekran olish ham, sichqoncha ham to'g'ri
ishlayapti. `aim-test.toml` dagi `area` Mac'dagi Yandex brauzeri uchun yozilgan (tepadagi 16%
brauzer paneli): Windows'da kadrlarga qarab to'g'rilang. Mac'da `--live` 35-45 soniyada
20-43 marta bosib, 6-16 marta tegdi: Windows'da shunga yaqin son chiqsa, yo'l to'g'ri.

**Windows'dagi sinov (2027-01-02, kalitsiz).** `freefall play` kalitsiz umuman boshlanmaydi: dry
run ham har qarorda Jev'ga so'rov yuboradi, `--decider local` esa "cannot see a game" deb rad
etiladi. Shuning uchun avval faqat modelga bog'liq bo'lmagan qismi sinaldi, o'yin
rejimining o'z kodi (`play.Grabber`, `play.play`, `Executor`) to'g'ridan-to'g'ri chaqirilib:

- **Oyna va kadr.** Oldingi oyna o'qildi, o'lchami to'g'ri chiqdi (Chrome, to'liq ochilgan,
  1920x1080 ekran, 100% masshtab: 1920 x 1032 px). Kadr qora emas, 576x288, to'r chizilgan
  (a-p ustunlar, 1-10 qatorlar). Kadr olish 31-137 ms.
- **`area`.** Windows'dagi Chrome'da tepadagi panel 87 px (8,5%), Mac'dagi 16% emas. Shu uchun
  alohida profil qo'shildi: `fork-notes\aim-test-windows.toml` (`area = [0, 85, 1000, 1000]`).
  Boshqa brauzer yoki masshtabda `--save-frames` bilan tekshiring.
- **Bosish yo'li (`--live` ga teng).** Model o'rniga qizil doirani rangi bo'yicha topadigan
  vaqtinchalik "qaror beruvchi" qo'yildi, qolgani o'zgarmagan: katak -> nuqta -> haqiqiy
  sichqoncha bosishi. 12 soniyada 30 ta bosish; hisob bo'yicha ulardan 8 tasida katak o'rtasi
  doiradan 45 px ichida edi, sahifa ham aynan 8 ta "hits" ko'rsatdi. Demak Windows'da bosish
  aytilgan katakning o'rtasiga tushadi (`SendInput`, 100% masshtab).
- Windows'da `playing in ...` qatorida dastur nomi chiqmaydi ("the window in front" deydi): bu
  kodda shunday yozilgan, xato emas.

**Windows'dagi sinov, Jev bilan (2027-01-02, kalit qo'yilgach).** `freefall doctor --ping`:
`openrouter:anthropic/claude-haiku-5.5` javob berdi (birinchi token 1102 ms). Keyin pastdagi
ikki buyruq `aim-test-windows.toml` bilan, har biri 30 soniya (katak 120 x 94 px, nishon 56 px
doira, sahifa 45 px ichidagi bosishni "hit" deb sanaydi):

| Yurish | Qarorlar | Nishonli | O'rtacha xato | Aynan o'z katagi | 45 px ichida | Qaror vaqti (mediana / 95%) |
|---|---|---|---|---|---|---|
| dry run | 63 | 57 | 50 px | 33 | 24 | 266 / 454 ms |
| `--live`, chap tugma | 69 | 40 | 67 px | 26 | 18 | 281 / 500 ms |

- `--live` da 40 ta bosish bo'ldi, sahifa **10 ta "hits"** ko'rsatdi. Mac'dagi oraliqqa mos
  (20-43 bosish, 6-16 tegish), demak Windows'da ekran olish ham, sichqoncha ham to'g'ri ishlaydi.
- Model bir katakdan ortiq adashmadi (eng katta xato dry run'da 111 px, `--live` da 137 px).
- Qaror Mac'dagidan tezroq chiqdi (mediana 266-281 ms, Mac'da 492-564 ms). Birinchi qaror
  1047 ms. Kadr olish medianasi 31 ms. O'lchov paytida fonda test suite ishlab turgan edi.
- `--live` da model 69 qarordan 29 tasida `wait` ni tanladi (dry run'da 63 tadan 6 ta), garchi
  qizil doira har safar kadrda ko'rinib turgan bo'lsa ham. **Sababi topildi va tuzatildi**
  (Mac'da, 2027-01-02): har qarorda modelga "oxirgi 6 ta harakat" ro'yxati ham yuborilardi va
  ro'yxatda hujumlar ko'rinsa, model "bu allaqachon qilingan" deb kutardi. Saqlangan 24 ta kadr
  Jev'ga qayta so'raldi: kutilgan 14 tasidan ro'yxat bilan 13 tasida yana kutdi, ro'yxatsiz
  14 tasida ham hujum qildi. Endi faqat kadr yuboriladi. Mac'da tuzatishdan keyin `--live`:
  68 qarorning 68 tasi hujum (avval 69 tadan 43 ta), 21 ta tegish (avval 16).

**Windows'da tuzatishdan keyin (`c41f38a`, 2027-01-02).** `aim-test-windows.toml`, `--live`,
chap tugma, ikki marta 30 soniyadan:

| Yurish | Qarorlar | Hujum | `wait` | Aynan o'z katagi | O'rtacha xato | Hits | Qaror vaqti (mediana / 95%) |
|---|---|---|---|---|---|---|---|
| tuzatishdan oldin | 69 | 40 | 29 | 26 | 67 px | 10 | 281 / 500 ms |
| keyin, 1-yurish | 68 | 68 | 0 | 31 | 67 px | 4 | 297 / 562 ms |
| keyin, 2-yurish | 70 | 70 | 0 | 37 | 61 px | 11 | 281 / 422 ms |

- `wait` yo'qoldi: ikkala yurishda ham har bir qaror hujum. Tuzatish Windows'da ham ishlaydi.
- Tegishlar soni ko'paymadi, yurishdan yurishga katta farq qiladi (4 va 11). Sababi aniqlikda,
  kutishda emas: bosish katakning o'rtasiga tushadi, doira esa shu o'rtadan 45 px dan uzoqroq
  bo'lsa, model doira ko'chmaguncha o'sha nuqtani qayta-qayta bosaveradi. 1-yurishda doira 17 marta
  joy almashtirdi, shundan 4 tasida tegdi; hisob bo'yicha 45 px ichidagi bosishlar 68 tadan 12 ta edi.

**Windows'da ehtimollik bo'yicha nuqtadan keyin (`61e712b`, 2027-01-02).** O'sha profil, o'sha
sahifa, `--live`, chap tugma, yana ikki marta 30 soniyadan:

| Yurish | Qarorlar | Hujum | Aynan o'z katagi | Hits | Qaror vaqti (mediana / 95%) |
|---|---|---|---|---|---|
| avval (`c41f38a`), 1-yurish | 68 | 68 | 31 | 4 | 297 / 562 ms |
| avval (`c41f38a`), 2-yurish | 70 | 70 | 37 | 11 | 281 / 422 ms |
| keyin (`61e712b`), 1-yurish | 67 | 67 | 43 | **24** | 375 / 438 ms |
| keyin (`61e712b`), 2-yurish | 67 | 67 | 46 | **18** | 312 / 500 ms |

- Tegishlar 4 va 11 dan 24 va 18 ga chiqdi: 67 bosishdan 24 va 18 tasi (avval 68 dan 4, 70 dan 11).
  Mac'dagi natijaga mos (68 bosishdan 33, u yerda 45 soniya va o'ng tugma).
- `wait` yana 0. Qaror vaqti biroz oshdi (mediana 312-375 ms, avval 281-297 ms): sababi
  tekshirilmagan, yurishlar orasidagi tarmoq farqi ham bo'lishi mumkin.
- Bosilgan nuqtaning o'zi o'lchanmadi: o'yin jurnali (`runs\play-*.jsonl`) faqat katakni yozadi,
  nuqtani emas. Shuning uchun bu yerda "o'rtacha xato" ustuni yo'q, faqat sahifa sanagan hits bor.

**O'ng tugma va ramka Windows'da (2027-01-02).** Buning uchun `fork-notes\input-test.html`
qo'shildi: `aim-test.html` ning o'zi, lekin qaysi tugma bosilganini va ramka o'lchamini sanaydi
va sonlarni oyna sarlavhasiga ham yozadi (`L` chap, `R` o'ng, `H` doiraga tegish, `D` ramkalar,
`C` doirani ichiga olgan ramkalar, oxirgi ramka o'lchami). Har biri `--live`, 20 soniya:

- **O'ng tugma** (`input-test-right.toml`, `click @ right`): 41 hujum, sahifada `L0 R41 H7`.
  Har bir bosish o'ng tugma bo'lib yetdi, chap tugma bir marta ham bosilmadi.
- **Ramka** (`input-test-drag.toml`, `drag @-60,-60 @+60,+60`): 30 ta harakat, sahifada
  `L30 D30 C15 231x113`. Har biri bitta ramka bo'lib yetdi, o'lchami 231 x 113 px (hisob bo'yicha
  230 x 113), 30 tadan 15 tasi doirani ichiga oldi.
- Bu ikki yurishda qaror medianasi 406 ms chiqdi (chap tugmadagi 281-297 ms dan sekinroq);
  sababi tekshirilmagan.
- **Yana sinalmagan:** 100% dan boshqa masshtab, Chrome'dan boshqa brauzer.

**`press ctrl+1` Windows'da (2027-01-02).** Chrome'da sinab bo'lmaydi (birinchi tabga o'tkazadi),
shuning uchun brauzer bo'lmagan kichik oyna qo'shildi: `fork-notes\key-test.py` (faqat Python va
tkinter kerak) va profili `fork-notes\key-test.toml`. Oyna kelgan tugmalarni sanaydi va sonlarni
sarlavhasiga yozadi: `C` Ctrl bosilgan holda kelgan "1", `P` Ctrl'siz "1", `O` boshqa tugmalar.

```powershell
Start-Process C:\ff\.venv\Scripts\pythonw.exe C:\ff\fork-notes\key-test.py
freefall play --profile C:\ff\fork-notes\key-test.toml --seconds 15 --live
```

(Ikkinchi buyruq boshlanganda sinov oynasi oldinda turishi kerak: oyna o'zi oldinga chiqadi,
buyruqni esa oldindan yozib, oyna ochilgach Enter bosing yoki ikkalasini bitta skriptdan yuriting.)

- `--live`, 15 soniya: 27 qaror, 27 tasi `group`, oyna sarlavhasi `Key Test C27 P0 O0`. Har bir
  harakat Ctrl bosilgan holda bitta "1" bo'lib yetdi, ortiqcha tugma kelmadi.
- Nazorat: o'sha profil `press 1` bilan (Ctrl'siz), 6 soniya: 12 harakat, `C0 P12 O0`. Demak
  oyna ikkalasini ajratadi va Ctrl oldingi yurishdan keyin bosilib qolmagan.
- Dry run (8 soniya, `--live` siz): 15 qaror, sarlavha `C0 P0 O0` bo'lib qoldi, hech narsa bosilmadi.
- Haqiqiy o'yinda (qo'shin guruhi rostdan tanlanishi) sinalmagan: bu yerda faqat tugma yetib
  borishi tekshirildi.

**Dota uchun boshlang'ich profil:** `fork-notes\dota-namuna.toml`. U yuklanadi va tekshiruvdan
o'tadi, lekin haqiqiy o'yinda sinalmagan: tugmalar (F1, A, Q, W, S) va maslahat matni o'yinga
qarab to'g'rilanadi. Warcraft III ichidagi DotA xaritasida qahramon qobiliyatlari boshqa
harflarda bo'ladi.

**Halol kutilma.** Bitta qahramonni boshqarish (yurish, urish, qobiliyat) endi mexanik jihatdan
mumkin. Lekin yarim soniyada bitta qaror va bir katak aniqlik bilan yaxshi o'ynashi kafolatlanmagan,
buni faqat haqiqiy o'yin ko'rsatadi. Warcraft'ning to'liq partiyasi (baza qurish va qo'shin
boshqarish birga) hali ham ancha qiyin: model faqat hozirgi kadrni ko'radi, oldingi
harakatlarini eslamaydi, xaritaning ekranda ko'rinmagan qismini bilmaydi. Hali yo'q narsalar: mini-xaritadan
foydalanish, kamerani surish strategiyasi, bir necha ekranli o'yin uchun profil almashtirish.
Dota 2 bo'lsa: faqat botlarga qarshi lokal o'yinda. Odamlarga qarshi onlayn o'yinda avtomatik
boshqaruv qoidabuzarlik, hisob bloklanishi mumkin.

## Ma'lum cheklovlar

- `game_over` ni aniqlash haqiqiy o'yinda hali sinalmagan (3 marta ketma-ket ko'rsa to'xtaydi).
- 5 daqiqa harakatsizlik, 10 daqiqa pauza yoki 5 ta muvaffaqiyatsiz qaror ham to'xtatadi.
- Xarajat taxmini (o'lchanmagan): o'yin rejimi soatiga taxminan $0.2-0.5.
- Mac'dagi o'lchov: bitta qaror o'rtacha 451 ms (nishon bilan 564 ms), 95% i 610 ms gacha, kadr olish
  taxminan 100-116 ms.
  Windows'da kadr olish o'lchandi (`freefall bench capture -n 30`, 1920x1080 ekran, `mss`):
  mediana 40,9 ms, JPEG 1,5 ms, kadr 45 KB. Windows'da nishonli qaror medianasi 266-281 ms,
  95% i 454-500 ms (10-qadam).

## Sinov natijalari

Windows'dagi Claude har bir sinovdan keyin to'ldiradi.

| Sana | Nima sinaldi | Natija | Tuzatish (commit) |
|---|---|---|---|
| 2027-01-02 | 1-qadam: dasturlar | Git 2.46, Python 3.12.10, gh va Visual Studio 2022 (C++) bor edi. Rust yo'q edi: `winget` bilan o'rnatildi (cargo 1.101.0) | - |
| 2027-01-02 | 3-qadam: venv va o'rnatish | O'tdi, `freefall --help` ishlaydi | - |
| 2027-01-02 | 5-6-qadam: sozlama va `freefall doctor` | Ishladi: ekran olish ok, mikrofon ok, kalit yo'qligini to'g'ri aytdi. `doctor --ping` yuritilmadi (kalit yo'q) | - |
| 2027-01-02 | 6-qadam: biz qo'shgan testlar | 210 o'tdi, 1 o'tkazib yuborildi. Rebase'dan keyin (nishonli o'yin rejimi bilan) ham o'tdi | - |
| 2027-01-02 | 6-qadam: to'liq suite | Ikki marta yuritildi, ikkalasida bir xil: 17972 o'tdi, 6 yiqildi, 228 o'tkazib yuborildi (47 daqiqa). 6 tasi ham test muhitiga bog'liq (Git Bash'dagi grep 3.0, soxta Store aliasi), Freefall kodida xato topilmadi. Tuzatishdan va rebase'dan keyin to'liq suite yana yuritildi: **18004 o'tdi, 0 yiqildi**, 229 o'tkazib yuborildi (46,5 daqiqa) | `9b48adf` |
| 2027-01-02 | 7-qadam: tinyasr.dll yig'ish | O'tdi, 26 soniya, kutubxona versiyasi 10 | - |
| 2027-01-02 | 7-qadam: o'zbekcha WAV tanish | Model yuklandi (35 MB). 7,9 soniyalik o'zbekcha yozuv taxminan 160 ms da to'g'ri tanildi (`tinyasr:uz`, `uz-2026`, `uz-cyrl`). `freefall run --voice-file` zanjiri ishga tushdi, lekin yozuvda buyruq yo'q edi: buyruq bilan va mikrofon bilan sinalmagan | - |
| 2027-01-02 | `default_apps.py` (jadvaldagi qator) | Nom qaytaradi: brauzer, musiqa, video, rasm, pdf, matn, hujjat, jadval. `mail`, `calendar`, `maps`: hech narsa. Dasturni ochish sinalmagan | - |
| 2027-01-02 | Kadr olish tezligi | `freefall bench capture -n 30`: mediana 40,9 ms (1920x1080, `mss`) | - |
| | 8-qadam: oddiy o'yinda dry run | Sinalmagan (`--auto` bilan profil yozdirish ham) | |
| | 8-qadam: oddiy o'yinda --live | Sinalmagan | |
| | 9-qadam: Red Alert / Generals / Warcraft | Sinalmagan: o'yin kerak | |
| 2027-01-02 | `freefall doctor --ping` | Rejalashtiruvchi (`claude-haiku-5.5`) javob berdi, birinchi token 1102 ms | - |
| 2027-01-02 | 10-qadam: aim-test sahifasida dry run | O'tdi (`aim-test-windows.toml`): 63 qaror, 57 nishonli, 33 tasi aynan o'z katagida, o'rtacha xato 50 px, qaror medianasi 266 ms. Kadrlarda to'r bor | - |
| 2027-01-02 | 10-qadam: aim-test sahifasida --live (hits soni) | O'tdi: 40 bosish, **10 hits** (30 soniya, chap tugma). Kalitsiz tekshiruvda rang bo'yicha topuvchi bilan 30 bosish: hisoblangan 8 tegish = sahifadagi 8 hits | - |
| 2027-01-02 | 10-qadam: `wait` tuzatishidan keyin --live (`c41f38a`) | Ikki yurish, 30 soniyadan: 68 tadan 68 va 70 tadan 70 qaror hujum, `wait` 0 (avval 69 tadan 29). Hits: 4 va 11 (avval 10) | - |
| 2027-01-02 | 10-qadam: o'ng tugma (`input-test-right.toml`) | O'tdi: 41 hujum = sahifada 41 o'ng bosish, chap 0, 7 tegish | - |
| 2027-01-02 | 10-qadam: ramka (`input-test-drag.toml`) | O'tdi: 30 harakat = 30 ramka, 231 x 113 px (kutilgan 230 x 113), 15 tasi doirani oldi | - |
| 2027-01-02 | 10-qadam: ehtimollik bo'yicha nuqtadan keyin --live (`61e712b`) | Ikki yurish, 30 soniyadan, chap tugma: 67 bosishdan **24** va **18** hits (avval 4 va 11). `wait` 0 | - |
| 2027-01-02 | 10-qadam: `press ctrl+1` (`key-test.py`, brauzer bo'lmagan oyna) | O'tdi: 27 harakat = 27 ta Ctrl+"1" (`C27 P0 O0`). Nazorat `press 1`: `C0 P12 O0`. Haqiqiy o'yinda sinalmagan | - |
| | 10-qadam: Dota yoki Warcraft'da nishonli profil | Sinalmagan: o'yin kerak | |
