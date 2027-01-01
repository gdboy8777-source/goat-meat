# goat-meat

**একটা ৫ সেকেন্ডের 3D ভিডিও — [Blood](https://github.com/anomalyco/blood) ল্যাঙ্গুয়েজ দিয়ে লেখা সিন।**

🎬 [`video/blood-scene-3d.mp4`](video/blood-scene-3d.mp4) — 1280×720, 30 fps, ঠিক 5.00 সেকেন্ড (150 ফ্রেম), H.264।

![poster](video/blood-scene-3d-poster.jpg)

---

## বাংলায়

এই রিপোতে কী আছে:

| পাথ | কী |
|---|---|
| `video/blood-scene-3d.mp4` | ফাইনাল ভিডিও — ৫ সেকেন্ডের 3D সিন |
| `blood/scene3d.blood` | একই সিন **Blood** ল্যাঙ্গুয়েজে লেখা (রে-ট্রেসার + PPM রাইটার) |
| `blood/package.blood` | Blood প্যাকেজ ম্যানিফেস্ট (`entry: bloodscene.main`, `deps: [math]`) |
| `render/render_scene.py` | যে রেন্ডারারটা আসলে ভিডিওটা বানিয়েছে (numpy ray tracer) |
| `render/make_video.sh` | ফ্রেম → MP4 এনকোডার |

**সিনটা কী:** মাঝখানে একটা বড় রক্তের ফোঁটা, তার চারপাশে ৭টা ফোঁটার হেলে-থাকা রিং ধীরে ঘুরছে,
৫টা ছোট প্লেটলেট রিংটা ক্রস করছে, পেছনে দুইটা ম্লান স্যাটেলাইট। আলো — উপরে বাঁদিক থেকে শক্ত
সাদা-উষ্ণ key light, পেছন থেকে লাল rim light, আর ক্যামেরার দিক থেকে ঠান্ডা fill। মেঝে ভেজা
কালো গ্রিড ফ্লোর, সব কিছুর রিফ্লেকশন পড়ে। ক্যামেরা ৫ সেকেন্ডে ৩৮° ঘোরে আর সামান্য দূরে-কাছে যায়।

**কীভাবে আবার বানাবে:**

```sh
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install numpy pillow imageio-ffmpeg
/tmp/venv/bin/python render/render_scene.py --frames-dir /tmp/frames     # ১৫০টা PNG, ~২৫ মিনিট (2 vCPU)
FFMPEG=$(/tmp/venv/bin/python -c 'import imageio_ffmpeg as i; print(i.get_ffmpeg_exe())') \
  render/make_video.sh /tmp/frames video/blood-scene-3d.mp4
```

**সৎভাবে একটা কথা:** এই স্যান্ডবক্সে Blood-এর টুলচেইন ইনস্টল করা যায়নি। Blood প্রি-বিল্ট
বাইনারি (`blood-0.0.30-linux-x86_64.tar.gz`) GitHub release asset হিসেবে আসে, আর release asset
গুলো `release-assets.githubusercontent.com` থেকে সার্ভ হয় — এই এনভায়রনমেন্টে ওই হোস্ট ব্লকড;
সোর্স থেকে বিল্ড করতে Clang 16+ লাগে, সেটাও নেই। তাই `blood/scene3d.blood` লেখা হয়েছে
(`v0.0.30` সিনট্যাক্স, `pkg.math` + `std.sys` অনুযায়ী) কিন্তু **কম্পাইল/রান করা হয়নি**।
ভিডিওটা বানিয়েছে `render/render_scene.py` — একই জ্যামিতি, একই মেটেরিয়াল, একই লাইট পাওয়ার,
একই ক্যামেরা পাথ, শুধু ভেক্টরাইজড numpy রে-ট্রেসার। টুলচেইন হাতে পেলে
`blood build bloodscene.main -o scene3d && ./scene3d` একই সিন রেন্ডার করবে।

---

## English

A five-second 3D scene clip: droplets of blood hovering over a wet grid floor, lit by a
warm key light, a red rim light and a cool fill, with a camera drifting through a 38°
orbit. Everything is analytic — spheres, one plane, three lights, one reflection bounce
— no meshes, no assets, no textures.

| Path | What it is |
|---|---|
| `video/blood-scene-3d.mp4` | The deliverable: 1280×720, 150 frames @ 30 fps, H.264 `yuv420p`, CRF 18 |
| `video/blood-scene-3d-poster.jpg` | Still from the last frame, for previews |
| `blood/scene3d.blood` | The same scene written in Blood: film-style ray tracer, PPM frames out |
| `blood/package.blood` | Blood package manifest (`entry: bloodscene.main`, `deps: [math]`) |
| `blood/README.md` | What is in the Blood file, how to build it, and its verified status |
| `render/render_scene.py` | The numpy tracer that rendered the committed MP4 |
| `render/make_video.sh` | Frames → MP4 (`ffmpeg`, CRF 18, faststart) + poster |
| `render/README.md` | Pipeline, timings, and the toolchain caveat in detail |

### Scene numbers

| | |
|---|---|
| Hero cell | r 0.82 at `(0, 1.16, 0)`, albedo `(0.26, 0.016, 0.024)`, spec 1.0, shininess 340 |
| Ring | 7 droplets, r 0.40, radius 2.25, tilted 13°, spinning 42° over the clip |
| Platelets | 5 droplets, r 0.145, orbit radius ~2.95 |
| Lights | key `(-5.2, 8.4, 4.6)` white 340 · rim `(2.4, 4.6, 4.9)` red 190 · fill `(3.4, 1.4, −4.6)` blue 26 |
| Camera | 36° vFOV, orbit −122° → −84°, distance 10.4 → 9.4, height 3.15 → 3.50, target `(0, 1.18, 0)` |
| Floor | `y = 0`, albedo 0.017–0.022, 1-unit grid fading at r 10, reflectance 0.68 |

### Regenerate the video

```sh
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install numpy pillow imageio-ffmpeg
/tmp/venv/bin/python render/render_scene.py --frames-dir /tmp/frames    # 150 PNGs, ~25 min on 2 vCPUs
FFMPEG=$(/tmp/venv/bin/python -c 'import imageio_ffmpeg as i; print(i.get_ffmpeg_exe())') \
  render/make_video.sh /tmp/frames video/blood-scene-3d.mp4
```

### Honest status of the Blood build

The scene is written in Blood, but the Blood toolchain is not installed here. `blood`
ships as a prebuilt release tarball whose download redirects to
`release-assets.githubusercontent.com` (blocked from this sandbox), and building it from
source needs Clang 16+, which is also absent. `blood/scene3d.blood` therefore follows the
`v0.0.30` language rules and the `pkg/math` / `std/sys` signatures in
[`anomalyco/blood`](https://github.com/anomalyco/blood) but has **not** been through
`blood check`. The committed MP4 comes from `render/render_scene.py`, which carries the
same scene numbers; the Blood file is the native version of the same shot.
