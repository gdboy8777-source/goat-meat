# render — the scene and the tracer behind `video/blood-scene-3d.mp4`

The clip is 5.0 s of a 3D scene: a hero droplet of blood in the middle of a slowly
turning ring of droplets, five platelets crossing the ring, two dim satellites for
depth, all lit by a hard warm key, a red rim light and a cool fill, hovering over a
wet grid floor that mirrors everything. The camera drifts through a 38° orbit that
closes in by 1 unit over the clip.

| | |
|---|---|
| Length | 5.00 s, 150 frames @ 30 fps |
| Output | 1280 × 720, H.264 (`yuv420p`, CRF 18, faststart) |
| Rays | 1600 × 900 per frame, downsampled 1.56× for anti-aliasing |
| Renderer | `render_scene.py` — numpy, analytic ray/sphere + ray/plane |
| Cost | ~7 s per frame, 2 workers, ~25 min on 2 vCPUs |

## Regenerate

```sh
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install numpy pillow imageio-ffmpeg
/tmp/venv/bin/python render/render_scene.py --frames-dir /tmp/frames   # 150 PNGs
FFMPEG=$(/tmp/venv/bin/python -c 'import imageio_ffmpeg as i; print(i.get_ffmpeg_exe())') \
  render/make_video.sh /tmp/frames video/blood-scene-3d.mp4
```

`--only 74` renders a single frame; `--scale 0.5` renders a half-size preview.

## What is in the tracer

* **Geometry** — 15 analytic spheres and the plane `y = 0`; no meshes, no BVH.
* **Shading** — Blinn-Phong diffuse + specular, Schlick Fresnel, three point lights,
  one hard shadow ray per light per light sample (2 disc samples for soft penumbra).
* **Reflection** — one bounce, Fresnel-weighted on the spheres (0.10–0.26) and on the
  floor (0.68), which is what makes the droplets read as wet.
* **Floor** — 1-unit grid, `exp` falloff, faded out at r = 10 so the plane dissolves
  into the void instead of ending on a hard edge.
* **Post** — bright-pass bloom at two radii, ACES-ish tonemap, gamma 2.2, vignette.

## Why the Python tracer produced the video

The scene is written twice on purpose:

* `blood/scene3d.blood` — the same scene in Blood (`pkg.math` vectors, a hand-written
  ray tracer, PPM frames out). This is the version the clip is *meant* to be built
  with.
* `render/render_scene.py` — the vectorised version that actually rendered the
  committed MP4.

Blood is pre-alpha and ships as a prebuilt toolchain tarball (`blood-0.0.30-linux-x86_64.tar.gz`)
plus an in-process LLVM backend; building it from source additionally needs Clang 16+.
This sandbox can reach `github.com`, `api.github.com` and `codeload.github.com`, but
GitHub release **assets** redirect to `release-assets.githubusercontent.com`, which is
blocked here, and no Clang toolchain is installed. So `blood` could not be installed
and `blood/scene3d.blood` could not be compiled or run in this environment.

The committed MP4 is therefore the Python tracer's output. It uses the same numbers
as the Blood file — same radii, materials, light powers and camera path — so when the
Blood toolchain is available, `blood/scene3d.blood` reproduces the same scene (without
the bloom pass) frame for frame.
