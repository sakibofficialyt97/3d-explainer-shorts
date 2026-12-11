# Explainer Shorts Pipeline (Blender + Remotion)

3D "How X Works" ধরনের Shorts বানানোর পাইপলাইন। প্রতিটা ভিডিওর **একটাই `shots.json` ফাইল** থাকে। Blender আর Remotion দুটোই সেটা পড়ে, তাই টাইমিং, ক্যামেরা কাট আর ক্যাপশন সব মিলে থাকে।
ফরম্যাটের বিশ্লেষণ পড়তে দেখো [DECODE_REPORT.md](DECODE_REPORT.md)।

## ⚡ Quick start: নতুন কম্পিউটারে শুরু (Windows)

**যা লাগবে:**
- Windows 10/11 আর একটা NVIDIA GPU (RTX হলে ভালো)
- [Blender 5.3](https://www.blender.org/download/)
- Node.js 20+
- Python 3.10+
- ffmpeg
- Git
- [Claude Code](https://claude.com/claude-code)
- একটা [ai33.pro](https://ai33.pro) অ্যাকাউন্ট (ভয়েসওভার, নিজের ক্লোন ভয়েস বা যেকোনো ভয়েস)

1. রিপো ক্লোন করো, তারপর সেটআপ চালাও। এটা টুলগুলো চেক করে, `npm install` আর `pip install` করে, আর `.env` বানায়:
   ```powershell
   git clone https://github.com/sakibofficialyt97/3d-explainer-shorts.git
   cd 3d-explainer-shorts
   powershell -ExecutionPolicy Bypass -File tools\setup.ps1
   ```
2. `.env` খুলে নিজের `AI33_API_KEY` আর `AI33_VOICE_ID` বসাও। `.env` কখনো কমিট হবে না।
3. রিয়েলিস্টিক মানুষের জন্য Blender-এ **MPFB** এক্সটেনশন আর **MakeHuman system assets** (CC0) ইনস্টল করো:
   - Blender → Edit → Preferences → Get Extensions → "MPFB" → Install।
   - MakeHuman-এর "makehuman_system_assets" (CC0) asset pack ডাউনলোড করো: <https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html>
   - Blender-এর সাইডবারে MPFB প্যানেলে যাও, তারপর "Load pack from zip" দিয়ে zip-টা লোড করো।
4. চরিত্রগুলো একবার বিল্ড করো (`blender/assets/characters/*.blend` তৈরি হয়):
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\setup.ps1 -Characters
   ```
5. ফোল্ডারটা **Claude Code**-এ খোলো আর লেখো: *"নতুন টপিক দাও"* / *"give me new video titles"*।
   - Claude [CLAUDE.md](CLAUDE.md) পড়ে ৫টা নতুন টাইটেল দেবে।
   - তুমি একটা বাছলে বাকি সব নিজে করবে: স্ক্রিপ্ট, ভয়েস, SFX, Blender সিন, প্রিভিউ, GPU রেন্ডার, ফাইনাল MP4।
   - ভিডিও তৈরি হবে `output/<project>/<project>.mp4`-এ।

> প্রতিযোগী চ্যানেলের কোনো ভিডিও, ভয়েস, চরিত্র বা ব্র্যান্ড কপি করা হয় না। শুধু ফরম্যাট আর স্টাইল একই, টপিক, স্ক্রিপ্ট আর ডিজাইন সব নতুন।

```
<repo>\
├─ output\                     ← ⭐ যা কিছু জেনারেট হয় সব এখানে (মুছে ফেললেও কোনো প্রজেক্টের ক্ষতি হয় না)
│  ├─ <project>\renders\shotNN\####.png   ← Blender ফ্রেম (সবচেয়ে বেশি জায়গা নেয়)
│  ├─ <project>\previews\                ← টেস্ট স্টিল, কন্ট্যাক্ট শিট
│  ├─ <project>\logs\                    ← রেন্ডার লগ
│  └─ <project>\<project>.mp4             ← ফাইনাল ভিডিও
├─ CLEAN_OUTPUT.bat            ← ⭐ ডাবল-ক্লিক: ফ্রেম/প্রিভিউ/লগ মুছে জায়গা খালি করে, ফাইনাল MP4 রেখে দেয়
├─ DECODE_REPORT.md            ← ৩টা ভিডিওর ডিকোড
├─ blender\
│  ├─ pipeline.py              ← build (সিন তৈরি) + render (শট রেন্ডার, শুধু GPU, GPU denoise)
│  ├─ scene_kit.py             ← প্রজেক্ট স্ক্রিপ্টের কমন হেল্পার (ম্যাটেরিয়াল, কি-ফ্রেম, blink, x-ray, লাইট)
│  ├─ preview_stills.py        ← এক সেশনে অনেকগুলো প্রিভিউ স্টিল: `-- <project> 31 115 208 ...`
│  ├─ assets\library.blend     ← (তুমি বানাবে) প্রতি অ্যাসেটের জন্য ১টা collection: foot, hand, skin_section...
│  └─ scenes\<project>.blend   ← build কমান্ড এখানে প্রতি ভিডিওর সিন সেভ করে
├─ studio\                     ← Remotion এডিটর
│  ├─ src\                     ← কম্পোজিশন, ক্যাপশন, প্লেসহোল্ডার
│  │   └─ house-style.json     ← ⭐ হাউস স্টাইল: সাউন্ড মিক্সের লেভেল + ক্যামেরা মুভের নিয়ম (সব ভিডিওতে কাজ করে)
│  ├─ public\projects\<project>\
│  │   ├─ shots.json           ← ভিডিওর মাস্টার ফাইল
│  │   ├─ vo.wav               ← ভয়েসওভার
│  │   ├─ captions.json        ← (ঐচ্ছিক) Whisper দিয়ে শব্দের টাইমিং
│  │   ├─ sfx\                 ← এই ভিডিওর SFX
│  │   └─ renders              ← junction (শর্টকাট) → output\<project>\renders, Remotion এখান থেকে ফ্রেম পড়ে
│  ├─ public\sfx\  public\music\   ← সব ভিডিওতে কমন SFX আর মিউজিক ("shared/..." দিয়ে রেফার করবে)
└─ tools\
   ├─ new_project.mjs          ← স্ক্রিপ্ট থেকে নতুন shots.json
   ├─ blender.ps1              ← Blender কমান্ড চালানোর শর্টকাট
   ├─ transcribe.py            ← ভয়েসওভার থেকে শব্দের টাইমিং (faster-whisper)
   ├─ voiceover.py             ← ক্লোন ভয়েসে ভয়েসওভার + শব্দের টাইমিং + শটের টাইমিং (ai33.pro)
   ├─ level_audio.py           ← ভয়েস, মিউজিক আর SFX এক রেফারেন্স লেভেলে আনে
   ├─ make_sfx.py              ← বেসিক SFX কিট বানায় (রয়্যালটি-ফ্রি)
   └─ render.mjs               ← ফাইনাল MP4 বা টেস্ট ফ্রেম রেন্ডার
```

## একটা ভিডিও বানানোর ধাপ

**1. স্ক্রিপ্ট লেখো** (৬০–৭৫ শব্দ, প্রতি লাইনে ১টা শট): `script.txt`
```
medium | auto | 3/4 low | If your shoe keeps rubbing your heel,
macro | action | 45 high | the friction starts to tear the layers of your skin apart.
cross_section | auto | front | The top layer separates from the layer underneath.
```
```powershell
node tools/new_project.mjs blister "How A Blister Forms 😮" script.txt
```

**2. ভয়েসওভার বানাও** (`.env`-এর `AI33_VOICE_ID` ভয়েসে, ai33.pro API দিয়ে):
```powershell
python tools/voiceover.py blister --dry-run
```
এটা টেক্সট আর আনুমানিক খরচ দেখায় (প্রতি অক্ষরে ~১.৫ ক্রেডিট, ৭০ শব্দের স্ক্রিপ্টে ~৬০০)। তারপর আসল কমান্ড:
```powershell
python tools/voiceover.py blister
```
এই একটা কমান্ড যা করে:
- `vo.mp3` বানায়
- `captions.json`-এ প্রতিটা শব্দের সঠিক সময় লেখে
- প্রতিটা শটের `start`/`end` ভয়েস অনুযায়ী ঠিক করে, যাতে কাট পড়ে লাইনের প্রথম শব্দের ঠিক আগে, বিরতির মাঝখানে
- ভয়েসের লেভেল −16 LUFS-এ আনে

**বিস্তারিত:**
- **ডিফল্ট গতি:** `AI33_SPEED=1.05` (কানে শুনে বাছাই করা, প্রতিযোগীর মতো একটু দ্রুত), শটের মাঝে বিরতি `AI33_PAUSE=0.25` সেকেন্ড। একবারের জন্য বদলাতে চাইলে `--speed 1.0` বা `--pause 0.15`।
- **পুরনো ভয়েস হারায় না:** আগের `vo.mp3` থাকলে সেটা `vo.<সময়>.mp3` নামে রেখে দেয়।
- **ডাউনলোড ব্যর্থ হলে:** টাস্ক আইডি দিয়ে আবার চালাও, নতুন খরচ লাগবে না: `--task <id>`। ব্যালেন্স দেখতে: `--credits`।
- **API key** থাকে প্রজেক্ট রুটের `.env` ফাইলে (`AI33_API_KEY`, `AI33_VOICE_ID`)। ফাইলটা কাউকে শেয়ার করবে না, git-এও দেবে না।
- **নিজের রেকর্ড করা ভয়েস দিতে চাইলে:** `vo.wav` রাখো, তারপর `python tools/transcribe.py blister` চালাও।

**3. টাইমিং চেক করো, 3D ছাড়াই।** Remotion Studio খুলে দেখো। প্রতিটা শট প্লেসহোল্ডার কার্ড হিসেবে দেখাবে, প্ল্যান করা ক্যামেরা মুভ সহ:
```powershell
cd studio; npm run studio
```

**4. Blender সিন বানাও:** প্রতি শটের জন্য একটা ক্যামেরা আর ক্যামেরা মুভ, স্টুডিও লাইট, আর অ্যাসেট (library থেকে আনা, নাহলে প্লেসহোল্ডার):
```powershell
.\tools\blender.ps1 build blister
```
তারপর `blender\scenes\blister.blend` খোলো আর অ্যাসেট অ্যানিমেট করো। প্রতিটা ক্যামেরার Custom Properties-এ সেই শটের `note` আর `vo` লেখা থাকে। টাইমলাইন মার্কার ধরে ক্যামেরা নিজে থেকেই বদলায়।

**5. রেন্ডার করো** (আগে প্রিভিউ, তারপর ফাইনাল):
```powershell
.\tools\blender.ps1 render blister --engine eevee --scale 50
.\tools\blender.ps1 render blister --engine cycles --shots 3,4
```

**6. SFX আর মিউজিক** `sfx\` বা `music\` ফোল্ডারে রাখো এবং `shots.json`-এ লিখে দাও (`at` মানে শট শুরু হওয়ার কত সেকেন্ড পরে বাজবে, `role` মানে কত জোরে)। তারপর **সব অডিও লেভেল করো** (এটা ছাড়া মিক্সের লেভেল ঠিক থাকবে না):
```powershell
python tools/level_audio.py all blister
```
তারপর ফাইনাল ভিডিও রেন্ডার করো:
```powershell
node tools/render.mjs blister
```
আউটপুট: `output/blister/blister.mp4` (1080×1920, 30fps, H.264)

## shots.json-এর ফিল্ড

| ফিল্ড | মানে |
|---|---|
| `start`, `end` | ভয়েসওভার টাইমলাইনে সেকেন্ড |
| `type` | `wide · medium · close · macro · cross_section · product`। এটা লেন্স, দূরত্ব আর DoF ঠিক করে |
| `camera` | **`auto`** (ডিফল্ট, হাউস নিয়ম থেকে বাছাই) অথবা একটা প্রিসেট: `hold_push · push_in · push_arc · push_tilt_up · push_tilt_down · reveal_pull_out · drift · static · pull_out · slow_zoom · orbit · pan_left · pan_right · tilt_up · tilt_down` |
| `action` | `true` হলে শটটা দ্রুত অ্যাকশন, তাই `auto` ক্যামেরা প্রায় স্থির রাখে |
| `cameraScale` | মুভ কতটা হবে তার গুণক, যেমন `0.5` = অর্ধেক, `1.5` = দেড় গুণ |
| `cameraHold`, `cameraDuration` | প্রিসেটের hold/duration (সেকেন্ড) এই শটের জন্য বদলাতে। যেমন macro থেকে মুখে reveal: `cameraScale 8, cameraHold 2, cameraDuration 2.4` |
| `angle` | সাধারণ লেখা: `3/4`, `side`, `45 high`, `low`, `top`, `front` |
| `asset` / `state` | library-র collection-এর নাম / shape key-র নাম (build কমান্ড শটের সময় এটাকে 0 থেকে 1-এ অ্যানিমেট করে) |
| `vo` | এই শটে বলা বাক্য (captions.json না থাকলে এটা থেকেই ক্যাপশন বানানো হয়) |
| `note` | অ্যানিমেটরের জন্য নোট |
| `postZoom` | এডিটে বাড়তি ডিজিটাল push-in, যেমন `0.04` |
| `sfx` | `[{ "at": 0.5, "file": "shared/pop.wav", "role": "detail", "gainDb": -2 }]`। `role` = `hero · action · detail · transition · bed` (লেভেল আসে house-style.json থেকে), `gainDb` = ছোট বাড়তি-কমতি। কমন ফাইল হলে `"shared/..."` |
| `mix` (ভিডিও লেভেলে) | শুধু এই ভিডিওর জন্য হাউস মিক্স বদলাতে, যেমন `{ "musicDb": -22, "roles": { "detail": -18 } }` |
| `brand` (ভিডিও লেভেলে) | `bgInner`, `bgOuter`, `captionColor`, `captionHighlight`, `font`। ডিফল্ট রঙ টিল, যাতে প্রতিযোগীর আকাশি-নীল থেকে আলাদা থাকে |

## হাউস স্টাইল: সাউন্ড আর ক্যামেরা (প্রতিটা ভিডিওতে অটোমেটিক)
সব নিয়ম এক ফাইলে: [studio/src/house-style.json](studio/src/house-style.json)। Remotion আর Blender দুটোই এটা পড়ে। প্রতিযোগীর ৩টা ভিডিও বিশ্লেষণ করে বানানো (বিস্তারিত [DECODE_REPORT.md](DECODE_REPORT.md)-এর ৩খ আর ৭ নম্বর অংশে)।

**সাউন্ড:** ভয়েস সবচেয়ে সামনে থাকে। মিউজিক ভয়েসের −20 dB নিচে। SFX তাদের `role` অনুযায়ী: hero −7, action −12, detail −16, transition −15, bed −20।
- একই শব্দ ৩ সেকেন্ডের মধ্যে আবার বাজলে প্রতিবার একটু নরম হয় (সর্বোচ্চ −4.5 dB), আর পিচ সামান্য বদলায়।
- এক সেকেন্ডে ২টার বেশি SFX থাকলে (bed বাদে) Remotion কনসোলে warning দেয়।
- এই dB মানগুলো কাজ করে শুধু যখন সব ফাইল একই রেফারেন্সে লেভেল করা থাকে। তাই নতুন SFX, মিউজিক বা ভয়েস যোগ করার পর একবার `python tools/level_audio.py all <project>` চালাও। আসল ফাইলগুলো `_orig\` ফোল্ডারে সেভ থাকে।

**এন্ডিং (`outro`, প্রতিটা ভিডিওতে অটোমেটিক):** ভিডিও শেষ শব্দে হুট করে থামে না।
- `tools/voiceover.py` শেষ শটটাকে শেষ শব্দের পরে আরো ২.২ সেকেন্ড (`tailSec`) লম্বা করে।
- শেষ শব্দের ০.২৫ সেকেন্ড পরে একটা নরম chime বাজে।
- শেষ ১ সেকেন্ডে ছবি, ক্যাপশন আর মিউজিক কালোয় ফেড হয়ে যায়।
- Blender প্রজেক্ট স্ক্রিপ্টে শেষ শটের অ্যানিমেশন টেইলের পুরো সময় চালু রাখো (জিনিস ধীরে থিতিয়ে পড়ে, ক্যামেরা চলতে থাকে)। কখনো ফ্রিজ করো না।
- এক ভিডিওতে বদলাতে চাইলে shots.json-এ লেখো `"outro": { "sfx": null }`।

**ক্যামেরা (`camera: "auto"`):**
- প্রথম শট `hold_push`: ০.৮ সেকেন্ড স্থির, তারপর ১৫% push-in।
- শেষ শট `reveal_pull_out`: ১.৬ সেকেন্ডে ৪০% পিছিয়ে পুরো জিনিসটা দেখায়।
- `action` শট `drift`: প্রায় স্থির।
- বাকি শট টাইপ অনুযায়ী: close/macro হলে push-in, ক্রস-সেকশন হলে push+arc অথবা push+tilt-up।
- পরপর দুই শটে একই মুভ হয় না।
- মুভগুলো স্মুথ ease দিয়ে হয়। push-in কাট থেকেই শুরু হয়, শেষে ধীরে থামে।
- প্রিসেটের সংখ্যা বদলালে সব ভিডিওর ক্যামেরা একসাথে বদলায়।

## রিয়েলিস্টিক ক্যারেক্টার (MPFB2 / MakeHuman)

- **গল্প ঠিক করে কে থাকবে আর কোথায়, কোনো কিছুই ফিক্সড না।** প্রতিটা ভিডিওতে গল্প অনুযায়ী নতুন মানুষ থাকবে: বয়স, লিঙ্গ, গায়ের রং, জাতি, পেশা আর পোশাক আলাদা। জায়গাটাও হবে গল্পের নিজের জায়গা। আগের ভিডিওর মানুষ বা জায়গা আবার ব্যবহার করা যাবে না।
- একটা ভিডিওর ভেতরে প্রতিটা মানুষের চেহারা সব শটে একই থাকে। তাই তার spec একবার লেখা হয় `blender/characters.py` → `CHARACTERS`-এ (বয়স, শরীর, skin, চোখ, চুল, পোশাক, rig, `look`)। এখনকার উদাহরণ: maya, kwame, aiko, arjun, grace, lucas, nadia, tom, zara। নতুন গল্পের জন্য নতুন spec যোগ করো।
- `look` দিয়ে চেহারা আলাদা করা যায়: `skin_blend` দুটো আসল skin texture মিশিয়ে মাঝামাঝি গায়ের রং বানায়। `hair_hsv` চুলের রং বদলায়, `recolor` পোশাকের রং বদলায়। append করার পর `C.tune_character(objs, name)` কল করতে হয়। কোন ভিডিওতে কে ছিল, সেটা `USED`-এ লিখে রাখো।
- বানাতে: `blender --background --python blender/characters.py -- <name|all> --still`। এটা `blender/assets/characters/<name>.blend` আর `output/_characters/` ফোল্ডারে একটা টেস্ট পোর্ট্রেট বানায়।
- **বাস্তব পরিবেশ:** `blender/environments.py`। এখানে ঘেরা, বাস্তব সেট বানানোর উপকরণ আছে: দেয়াল, ছাদ, জানালা, আলো আর ম্যাটেরিয়াল (কাঠ, টাইল, পাথর, কাপড়, পাতা, ঘাস, আকাশ)। এখনকার সেট: kitchen, living_room, bathroom, bedroom, office, clinic, park। গল্প অন্য কোথাও ঘটলে (পাহাড়, গাড়ি, পুল, স্কুল, রাস্তা) সেই জায়গার জন্য নতুন `set_<name>` লেখো। ব্যবহার: `env = E.build("kitchen", col, variant=2)`। এটা ফেরত দেয় `env["lights"]` আর `env["anchors"]`। টেস্ট: `blender --background --python blender/environments.py -- <set> --with <character>`। মানুষের শট টিল ব্যাকগ্রাউন্ডে হবে না। শুধু কোষ, ক্রস-সেকশন জাতীয় শট সাদামাটা ব্যাকগ্রাউন্ডে চলবে।
- অ্যানিমেশন হেল্পার: `blender/anim_kit.py`। এতে আছে: rig-এর ঘোরানোর দিক মেপে নেওয়া (হাত, পা, হাঁটু), পোজ, পা মেঝেতে রেখে বসা বা লাফ, ক্যামেরা বসানো (`camera_at`), ক্যামেরা কাঁপানো (`add_shake`), স্পার্ক বা ধুলো (`burst`), তীর (`arrow`)। উদাহরণ: `blender/projects/falling_elevator.py`। চুল ধূসর দেখালে `look`-এ `hair_color` দাও।
- প্রজেক্ট স্ক্রিপ্টে লোড করতে: `C.append_character("maya", collection)`। উদাহরণ: `blender/projects/contact_lens.py` আর `blender/projects/bruise_color.py` (চামড়ায় দাগ: `add_bruise` MPFB স্কিনের উপর একটা মাস্ক মেশায়)। হাত IK দিয়ে চলে, চোখের পাতা `orbicularis03/04` হাড় দিয়ে (blink), চোখ `eye.L/R` দিয়ে।
- নতুন মানুষ লাগলে `CHARACTERS`-এ একটা নতুন entry যোগ করো। পশু-পাখি MPFB-তে নেই, তাই সেগুলোর জন্য আলাদা সোর্স লাগবে।
- MPFB extension (GPL) আর MakeHuman system assets (CC0) ইনস্টল করা আছে। ডাউনলোড করা zip-গুলো রাখা আছে `downloads/` ফোল্ডারে।

## নিয়ম (এগুলো ভাঙলে টাইমিং মিলবে না)
- ফ্রেম নম্বর: ফ্রেম 1 মানে 0.0s। একটা শট চলে `round(start*fps)+1` থেকে `round(end*fps)` ফ্রেম পর্যন্ত।
- Blender **ট্রান্সপারেন্ট PNG** রেন্ডার করে, আর ব্যাকগ্রাউন্ড গ্রেডিয়েন্ট Remotion বসায়। তাই সব শটে ব্যাকগ্রাউন্ড ১০০% একই থাকে, আর ব্র্যান্ডের রঙ বদলাতে শুধু একটা জায়গায় পরিবর্তন লাগে।
- কোনো ফাইল (রেন্ডার, ভয়েস, SFX, মিউজিক) না থাকলে ভিডিও ভাঙে না। সেই জায়গায় প্লেসহোল্ডার বসে, অথবা অংশটা বাদ পড়ে, আর কনসোলে warning দেখায়।

## স্ট্যাটাস (2026-12-08)
- ✅ **Blender 5.3** ইনস্টল করা আছে (`C:\Program Files\Blender Foundation\Blender 5.3`)।
- ✅ পুরো পাইপলাইন শুরু থেকে শেষ পর্যন্ত টেস্ট করা হয়েছে, পাইলট প্রজেক্ট `pilot-blister` দিয়ে:
  - `build` কমান্ড ৬টা ক্যামেরা আর ৭৮০ ফ্রেমের সিন বানিয়েছে।
  - `render` কমান্ড (EEVEE, 50% রেজোলিউশন) সব শট রেন্ডার করেছে প্রায় ৮৬ সেকেন্ডে।
  - Remotion থেকে ফাইনাল ভিডিও `output/pilot-blister/pilot-blister.mp4` বের হয়েছে (26s, 1080×1920)।
- পাইলটে এখনো সত্যিকারের 3D মডেল নেই। এর জায়গায় প্লেসহোল্ডার বসানো আছে: পায়ের জন্য একটা গোলক, আর চামড়ার ক্রস-সেকশনের জন্য ৩ স্তরের ব্লক।
- পাইলটে ভয়েস, SFX বা মিউজিক ফাইল নেই, তাই ভিডিওটা নিঃশব্দ।

## কোয়ালিটি টেস্ট: `stitches-test` (প্রতিযোগীর স্টাইলে নিজের বানানো ভার্সন)
- স্ক্রিপ্ট নিজের লেখা, ভয়েস vidIQ (ElevenLabs "Chris"), SFX নিজে বানানো (`tools/make_sfx.py`), সব 3D কোড দিয়ে বানানো।
- 3D সিন বানায় `blender/projects/stitches_test.py`। এতে আছে: লোমওয়ালা পা (SSS স্কিন শেডার), Geometry Nodes দিয়ে বানানো কাটা দাগ যা সেলাইয়ের সাথে সাথে বন্ধ হয়, বাঁকা সুই, গিঁট সহ ৭টা সেলাই, লাল হয়ে ফুলে ওঠা, আর চামড়ার ক্রস-সেকশন (collagen আর রক্তনালী বেড়ে ওঠা)।
```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python blender\projects\stitches_test.py
.\tools\blender.ps1 render stitches-test --engine cycles --samples 40
node tools/render.mjs stitches-test
```

## জায়গা খালি করা (`output` ফোল্ডার)

- **যা কিছু জেনারেট হয় সব যায় `output\<project>\`-এ:** Blender ফ্রেম, প্রিভিউ, লগ আর ফাইনাল MP4। প্রজেক্টের আসল জিনিস থাকে অন্য জায়গায়: স্ক্রিপ্ট, `shots.json`, ভয়েস, SFX, `.blend` সিন আর ক্যারেক্টার। এগুলো `output`-এ থাকে না।
- **এক ক্লিকে পরিষ্কার:** `CLEAN_OUTPUT.bat`-এ ডাবল-ক্লিক করো।
  - প্রথমে দেখায় কত GB খালি হবে আর কোন কোন ভিডিও রাখা হবে, তারপর Y/N জিজ্ঞেস করে।
  - মুছে ফেলে: ফ্রেম, প্রিভিউ, টেস্ট স্টিল আর লগ।
  - রেখে দেয়: ফাইনাল `*.mp4`।
- **পুরো `output` ফোল্ডার মুছে দেওয়াও নিরাপদ।** তবে আগে দরকারি MP4 অন্য কোথাও কপি করে নিও।
- **পরে আবার দরকার হলে:** `render` কমান্ড ফ্রেমগুলো নতুন করে বানাবে, আর `studio\public\projects\<project>\renders` junction নিজে থেকেই আবার তৈরি হবে।
- **রেন্ডার মাঝপথে থেমে গেলে:** `--resume` দিয়ে আবার চালাও। যে ফ্রেমগুলো আগেই আছে সেগুলো বাদ দিয়ে বাকিগুলো রেন্ডার হবে।
- `downloads\` ফোল্ডারে আছে MPFB আর MakeHuman-এর ইনস্টলার zip (≈312 MB)। এগুলো আগেই ইনস্টল হয়ে গেছে, তাই চাইলে মুছে ফেলতে পারো। পরে আবার ইনস্টল করতে হলে তখন নতুন করে ডাউনলোড করতে হবে।

## দরকারি কমান্ড
```powershell
.\tools\blender.ps1 render pilot-blister --still 250
```
উপরের কমান্ড শুধু একটা ফ্রেম রেন্ডার করে `output\<project>\previews\`-এ রাখে। লাইট বা ম্যাটেরিয়াল দ্রুত চেক করতে এটা কাজে লাগে।
