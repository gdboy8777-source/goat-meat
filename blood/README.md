# blood/scene3d — the scene in Blood

`scene3d.blood` is the same five-second clip written in
[Blood](https://github.com/anomalyco/blood) (pre-alpha `v0.0.30` syntax): droplets of
blood hovering in a tilted ring over a wet studio floor, ray traced per pixel with
`pkg.math` `Vec3`, written out as binary PPM frames.

```sh
# needs the Blood toolchain on PATH (Clang 16+ underneath)
blood new bloodscene --lib                       # or: blood load .
blood check blood/scene3d.blood
blood build bloodscene.main -o /tmp/scene3d      # entry is declared in package.blood
/tmp/scene3d                                     # writes frames/frame_0000.ppm .. frame_0149.ppm
render/make_video.sh frames video/blood-scene-3d.mp4
```

`blood build` also accepts the explicit entry name `bloodscene.main`, which is why
`package.blood` pins `entry: "bloodscene.main"`. Output is 640 × 360 at 30 fps — small
enough that one core renders the whole clip in a coffee break, and `render/make_video.sh`
scales nothing, so the mp4 keeps those dimensions.

## What the file contains

| Region | What it does |
|---|---|
| `Sphere` / `Light` / `Camera` / `Hit` | The whole scene vocabulary: four `@derive(Copy)` structs |
| `scene_at(frame)` | Hero cell, 7-droplet tilted ring, 5 platelets, 2 satellites — all animated off `frame` |
| `camera_at(frame)` | 38° orbit at 3.15–3.50 m height, looking at the ring |
| `primary_ray` | Pinhole camera, 36° vertical FOV, no distortion |
| `intersect_spheres`, `floor_t`, `occluded` | Analytic intersection and shadow rays |
| `shade`, `floor_albedo`, `background` | Blinn-Phong + Fresnel, the fading floor grid, the void |
| `trace` | Primary ray, one reflection bounce, distance haze |
| `render_frames`, `main` | PPM (P6) writer, `needs { std.sys.Host }`, exit code |

## Status

**Not compiled here.** This sandbox cannot install the Blood toolchain: the install
path is the GitHub release asset `blood-0.0.30-linux-x86_64.tar.gz`, and release
assets redirect to `release-assets.githubusercontent.com`, which is not reachable from
this environment; building from source additionally needs Clang 16+, which is not
installed. The syntax above follows `skills/blood/SKILL.md` from the `v0.0.30` tree and
the `pkg/math` / `std/sys` signatures in that same tree, but treat it as unverified
until it has been through `blood check`.

The committed video was rendered by `render/render_scene.py`, which uses the same
scene numbers — see [`../render/README.md`](../render/README.md).
