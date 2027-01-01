# Freefall forkini Windows 11'da yig'ish va sinash

Bu fayl faqat bizning fork uchun (`khalmurad/freefall`, `tinyasr-uzbek` branch'i). Asl repoga
(`walidboulanouar/freefall`) PR ochilganda bu fayl kiritilmaydi.

Yozilgan sana: 2027-01-02. Mac'da (M1, macOS 26) hammasi sinalgan. **Windows'da hali hech narsa
sinalmagan**: pastdagi qadamlar kodni o'qib yozilgan, birinchi urinishda tuzatish kerak bo'lishi
tabiiy.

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
| tinyasr o'zbek nutq modeli | Yig'ish skripti Windows'ni hisobga olgan (`tinyasr.dll`). Sinalmagan. |
| Ovoz bilan vazifa (`freefall run --voice --stt tinyasr:uz`) | Mac'da ham faqat ilova orqali sinalgan, CLI orqali sinalmagan. |
| "brauzerni och" kabi standart dastur (`default_apps.py`) | Windows yo'li yozilgan (`AssocQueryStringW`). Sinalmagan. |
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

Mac'da bular o'tgan (82 + 64 + qolganlari). Windows'da yiqilgan test bo'lsa, bu birinchi
tuzatiladigan narsa. Hammasi o'tgach, to'liq suite bir marta:

```powershell
.venv\Scripts\python -m pytest -p no:cacheprovider
```

## 7-qadam. tinyasr (o'zbek nutqi)

```powershell
.venv\Scripts\python scripts\build_tinyasr.py
freefall speech-model install tinyasr:uz
```

Birinchisi `tinyasr.dll` ni yig'ib `%USERPROFILE%\.freefall\models\tinyasr\` ga qo'yadi (git va
cargo kerak, bir daqiqadan kam). Ikkinchisi o'zbek modelini yuklaydi (taxminan 35 MB).

Sinov: 16 kHz mono WAV faylga o'zbekcha gap yozib oling va:

```powershell
freefall run --voice-file C:\ff\sinov.wav --stt tinyasr:uz
```

Bu buyruq shakli sinalmagan. Ishlamasa `freefall run --help` dan `--voice-file` va `--stt`
ni ko'rib to'g'rilang. Mikrofon bilan: `freefall run --voice --stt tinyasr:uz` (dry run,
hech narsa bosilmaydi). Mac'da M1'da bitta gap 60-250 ms da tanilgan.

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

2027-01-02 da qo'shildi, Mac'da sinalgan (Windows'da hali yo'q). Profilda nuqta o'rniga `@`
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
  chapda qator raqamlari (1, 2, 3...). Model katakni aytadi (masalan `k7`), nuqta shu
  katakning o'rtasi. Chiqishda `attack@k7` ko'rinadi.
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

**Dota uchun boshlang'ich profil:** `fork-notes\dota-namuna.toml`. U yuklanadi va tekshiruvdan
o'tadi, lekin haqiqiy o'yinda sinalmagan: tugmalar (F1, A, Q, W, S) va maslahat matni o'yinga
qarab to'g'rilanadi. Warcraft III ichidagi DotA xaritasida qahramon qobiliyatlari boshqa
harflarda bo'ladi.

**Halol kutilma.** Bitta qahramonni boshqarish (yurish, urish, qobiliyat) endi mexanik jihatdan
mumkin. Lekin yarim soniyada bitta qaror va bir katak aniqlik bilan yaxshi o'ynashi kafolatlanmagan,
buni faqat haqiqiy o'yin ko'rsatadi. Warcraft'ning to'liq partiyasi (baza qurish va qo'shin
boshqarish birga) hali ham ancha qiyin: model faqat hozirgi kadrni ko'radi, xotirasi oxirgi 6 ta
harakat, xaritaning ekranda ko'rinmagan qismini bilmaydi. Hali yo'q narsalar: mini-xaritadan
foydalanish, kamerani surish strategiyasi, bir necha ekranli o'yin uchun profil almashtirish.
Dota 2 bo'lsa: faqat botlarga qarshi lokal o'yinda. Odamlarga qarshi onlayn o'yinda avtomatik
boshqaruv qoidabuzarlik, hisob bloklanishi mumkin.

## Ma'lum cheklovlar

- `game_over` ni aniqlash haqiqiy o'yinda hali sinalmagan (3 marta ketma-ket ko'rsa to'xtaydi).
- 5 daqiqa harakatsizlik, 10 daqiqa pauza yoki 5 ta muvaffaqiyatsiz qaror ham to'xtatadi.
- Xarajat taxmini (o'lchanmagan): o'yin rejimi soatiga taxminan $0.2-0.5.
- Mac'dagi o'lchov: bitta qaror o'rtacha 451 ms (nishon bilan 564 ms), 95% i 610 ms gacha, kadr olish
  taxminan 100-116 ms.
  Windows'da o'lchang va jadvalga yozing.

## Sinov natijalari

Windows'dagi Claude har bir sinovdan keyin to'ldiradi.

| Sana | Nima sinaldi | Natija | Tuzatish (commit) |
|---|---|---|---|
| | 6-qadam: biz qo'shgan testlar | | |
| | 6-qadam: to'liq suite | | |
| | 7-qadam: tinyasr.dll yig'ish | | |
| | 7-qadam: o'zbekcha WAV tanish | | |
| | 8-qadam: oddiy o'yinda dry run | | |
| | 8-qadam: oddiy o'yinda --live | | |
| | 9-qadam: Red Alert / Generals / Warcraft | | |
| | 10-qadam: aim-test sahifasida dry run | | |
| | 10-qadam: aim-test sahifasida --live (hits soni) | | |
| | 10-qadam: Dota yoki Warcraft'da nishonli profil | | |
