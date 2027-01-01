#!/usr/bin/env python3
"""Render the 5-second 3D "blood droplets" scene: PNG frames + MP4.

The scene is plain data -- nineteen spheres, one wet studio floor, three lights
and an orbiting camera -- so the same numbers are mirrored by the Blood version
of the scene in ``blood/scene3d.blood``.

Renderer: a compact numpy ray tracer.
  * analytic ray/sphere and ray/plane intersection (float32, tile-wise)
  * Blinn-Phong diffuse + specular with a Schlick Fresnel term
  * Fresnel-weighted one-bounce reflection (wet floor + wet spheres)
  * soft shadows from a small disc light
  * ACES-ish tonemap, bloom, vignette

Usage:
    python render_scene.py --frames-dir frames              # all 150 frames
    python render_scene.py --frames-dir frames --only 0     # one frame
    python render_scene.py --frames-dir frames --scale 0.5  # fast preview
"""

from __future__ import annotations

import argparse
import math
import multiprocessing as mp
import os
from dataclasses import dataclass

import numpy as np

# --------------------------------------------------------------------------- #
# output / clip settings
# --------------------------------------------------------------------------- #
WIDTH = 1280           # output (mp4) width
HEIGHT = 720           # output (mp4) height
RENDER_WIDTH = 1600    # rays are cast at 1600x900, then box-downsampled to
RENDER_HEIGHT = 900    # 1280x720: 1.56 samples per output pixel = cheap AA
FPS = 30
SECONDS = 5.0
N_FRAMES = int(round(FPS * SECONDS))  # 150

FOV_Y_DEG = 36.0
RAY_EPS = 1e-3
EXPOSURE = 1.0
F32 = np.float32

# --------------------------------------------------------------------------- #
# scene description (mirrored by blood/scene3d.blood)
# --------------------------------------------------------------------------- #


@dataclass
class Sphere:
    center: tuple[float, float, float]
    radius: float
    albedo: tuple[float, float, float]
    specular: float
    shininess: float
    reflect: float


@dataclass
class Light:
    position: tuple[float, float, float]
    color: tuple[float, float, float]
    power: float
    softness: float   # disc radius used for penumbra samples (0 = point)
    shadow: bool = True


PLANE_ALBEDO = (0.017, 0.018, 0.022)
PLANE_REFLECT = 0.68
PLANE_SPECULAR = 0.7
PLANE_SHININESS = 420.0
GRID_STEP = 1.0
GRID_WIDTH = 0.030
GRID_GAIN = 1.10
GRID_FADE = 10.0


def norm(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.sqrt(np.sum(v * v, axis=-1, keepdims=True)), F32(1e-9))


def smoothstep(a: float, b: float, x: float) -> float:
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


# --------------------------------------------------------------------------- #
# animation: droplets hover in a ring, platelets orbit, the camera drifts
# --------------------------------------------------------------------------- #
RING_COUNT = 7
RING_RADIUS = 2.25
RING_TILT = math.radians(13.0)
PLATELET_COUNT = 5

CENTER_MAT = ((0.26, 0.016, 0.024), 1.0, 340.0, 0.26)
RING_MAT = ((0.46, 0.022, 0.028), 1.0, 280.0, 0.18)
PLATELET_MAT = ((0.74, 0.055, 0.055), 1.0, 420.0, 0.10)


def scene_at(frame: int):
    u = frame / max(N_FRAMES - 1, 1)
    ease = smoothstep(0.0, 1.0, u)

    spin = math.radians(-42.0 * ease)
    spheres: list[Sphere] = []

    spheres.append(
        Sphere(
            (0.0, 1.16 + 0.02 * math.sin(2.0 * math.pi * u), 0.0),
            0.82,
            *CENTER_MAT,
        )
    )

    ct, st = math.cos(RING_TILT), math.sin(RING_TILT)
    for i in range(RING_COUNT):
        a = spin + 2.0 * math.pi * i / RING_COUNT
        bob = 0.10 * math.sin(2.0 * math.pi * u + i * 1.7)
        r = RING_RADIUS + 0.08 * math.sin(2.0 * math.pi * u * 1.5 + i)
        lx, lz = r * math.cos(a), r * math.sin(a)
        spheres.append(
            Sphere(
                (lx * ct, 1.22 + lx * st + bob, lz),
                0.40 + 0.025 * math.sin(i * 2.1),
                *RING_MAT,
            )
        )

    for i in range(PLATELET_COUNT):
        a = -spin * 1.6 + 2.0 * math.pi * i / PLATELET_COUNT + 0.6
        r = 2.95 + 0.22 * math.sin(2.0 * math.pi * u + i * 2.4)
        y = 0.55 + 1.15 * (0.5 + 0.5 * math.sin(2.0 * math.pi * u * 0.9 + i * 1.1))
        spheres.append(Sphere((r * math.cos(a), y, r * math.sin(a)), 0.145, *PLATELET_MAT))

    # two far, dim satellites: depth cue without stealing attention
    spheres.append(Sphere((6.4, 2.9, 4.6), 0.30, (0.26, 0.020, 0.024), 0.9, 200.0, 0.05))
    spheres.append(Sphere((-5.6, 3.6, 3.8), 0.22, (0.26, 0.020, 0.024), 0.9, 200.0, 0.05))

    lights = [
        Light((-5.2, 8.4, 4.6), (1.0, 0.95, 0.90), 340.0, 0.45),
        Light((2.4, 4.6, 4.9), (1.0, 0.14, 0.09), 190.0, 0.28),
        Light((3.4, 1.4, -4.6), (0.30, 0.44, 0.86), 26.0, 0.60, shadow=False),
    ]

    ang = math.radians(-122.0 + 38.0 * ease)
    dist = 10.4 - 1.0 * ease
    cam_pos = np.array(
        [dist * math.cos(ang), 3.15 + 0.35 * ease, dist * math.sin(ang)], dtype=F32
    )
    target = np.array([0.0, 1.18, 0.0], dtype=F32)
    return spheres, lights, cam_pos, target


# --------------------------------------------------------------------------- #
# camera
# --------------------------------------------------------------------------- #
def camera_rays(cam_pos: np.ndarray, target: np.ndarray, w: int, h: int,
                y0: int = 0, y1: int | None = None) -> np.ndarray:
    if y1 is None:
        y1 = h
    forward = norm(target - cam_pos)
    right = norm(np.cross(forward, np.array([0.0, 1.0, 0.0], dtype=F32)))
    up = np.cross(right, forward)
    tscale = math.tan(math.radians(FOV_Y_DEG) * 0.5)
    xs = ((np.arange(w, dtype=F32) + F32(0.5)) / w * 2.0 - 1.0) * F32(tscale * w / h)
    ys = (F32(1.0) - (np.arange(y0, y1, dtype=F32) + F32(0.5)) / h * 2.0) * F32(tscale)
    gx, gy = np.meshgrid(xs, ys)
    dirs = forward + gx[..., None] * right + gy[..., None] * up
    return norm(dirs.reshape(-1, 3))


# --------------------------------------------------------------------------- #
# intersection kernels (manual arithmetic: faster than einsum at this size)
# --------------------------------------------------------------------------- #
def intersect_spheres(origins, dirs, centers, radii):
    n = origins.shape[0]
    best_t = np.full(n, np.inf, dtype=F32)
    best_i = np.full(n, -1, dtype=np.int32)
    ox = origins[:, 0:1] - centers[None, :, 0]
    oy = origins[:, 1:2] - centers[None, :, 1]
    oz = origins[:, 2:3] - centers[None, :, 2]
    b = dirs[:, 0:1] * ox + dirs[:, 1:2] * oy + dirs[:, 2:3] * oz
    c = ox * ox + oy * oy + oz * oz - radii[None, :] * radii[None, :]
    disc = b * b - c
    np.maximum(disc, 0.0, out=disc)
    sq = np.sqrt(disc)
    t0 = -b - sq
    t1 = -b + sq
    t = np.where(t0 > RAY_EPS, t0, t1)
    invalid = (disc <= 0.0) | (t <= RAY_EPS)
    t[invalid] = np.inf
    idx = np.argmin(t, axis=1)
    rows = np.arange(n)
    best_t = t[rows, idx]
    best_i = np.where(np.isfinite(best_t), idx, -1).astype(np.int32)
    return best_t, best_i


def intersect_plane(origins, dirs, height=0.0):
    dy = dirs[:, 1]
    t = np.full(dy.shape[0], np.inf, dtype=F32)
    ok = dy < F32(-1e-6)
    t[ok] = (height - origins[ok, 1]) / dy[ok]
    t[(t <= RAY_EPS)] = np.inf
    return t


def shadow_mask(points, light_pos, centers, radii) -> np.ndarray:
    lx = light_pos[0] - points[:, 0]
    ly = light_pos[1] - points[:, 1]
    lz = light_pos[2] - points[:, 2]
    dist = np.sqrt(lx * lx + ly * ly + lz * lz)
    inv = F32(1.0) / np.maximum(dist, F32(1e-9))
    lx *= inv
    ly *= inv
    lz *= inv
    ox = points[:, 0:1] - centers[None, :, 0]
    oy = points[:, 1:2] - centers[None, :, 1]
    oz = points[:, 2:3] - centers[None, :, 2]
    b = lx[:, None] * ox + ly[:, None] * oy + lz[:, None] * oz
    c = ox * ox + oy * oy + oz * oz - radii[None, :] * radii[None, :]
    disc = b * b - c
    hit = disc > 0.0
    sq = np.sqrt(np.maximum(disc, 0.0))
    t0 = -b - sq
    t1 = -b + sq
    near = (t0 > RAY_EPS) & (t0 < dist[:, None])
    inside = (t0 <= RAY_EPS) & (t1 > RAY_EPS) & (t1 < dist[:, None])
    return ~(hit & (near | inside)).any(axis=1)


# --------------------------------------------------------------------------- #
# shading
# --------------------------------------------------------------------------- #
def floor_albedo(p: np.ndarray) -> np.ndarray:
    """Dark polished floor with a faint grid that fades into the darkness."""
    base = np.array(PLANE_ALBEDO, dtype=F32)
    x = p[:, 0]
    z = p[:, 2]
    fx = np.abs(x / GRID_STEP - np.round(x / GRID_STEP))
    fz = np.abs(z / GRID_STEP - np.round(z / GRID_STEP))
    line = np.maximum(
        np.exp(-((fx / GRID_WIDTH) ** 2)), np.exp(-((fz / GRID_WIDTH) ** 2))
    )
    r = np.sqrt(x * x + z * z)
    fade = np.clip(1.0 - r / GRID_FADE, 0.0, 1.0) ** 1.5
    gain = 1.0 + GRID_GAIN * line * fade
    return base[None, :] * gain[:, None]


def light_offsets(light: Light, frame: int, samples: int) -> list[np.ndarray]:
    """Fixed disc samples per light per frame: reproducible and seam-free."""
    if samples <= 1 or light.softness <= 0.0:
        return [np.zeros(3, dtype=F32)]
    out = []
    for k in range(samples):
        a = 2.0 * math.pi * ((k + 0.5) / samples) + frame * 0.37
        out.append(np.array([math.cos(a), math.sin(a), 0.35 * math.cos(2.0 * a)],
                            dtype=F32) * F32(light.softness))
    return out


def shade(points, normal, view_dir, albedo, specular, shininess, reflect_amount,
          centers, radii, lights, frame=0, shadows=True):
    col = np.zeros_like(points)
    offset = points + normal * F32(2e-3)
    ndotv = np.clip(-(normal * view_dir).sum(axis=1), 0.0, 1.0)
    fres = 0.04 + 0.96 * (1.0 - ndotv) ** 5.0

    for light in lights:
        lpos = np.array(light.position, dtype=F32)
        lcol = np.array(light.color, dtype=F32)
        samples = 2 if light.softness > 0.0 else 1
        offsets = light_offsets(light, frame, samples)
        acc = np.zeros_like(points)
        for jitter in offsets:
            lpos_s = lpos + jitter
            lv = lpos_s - offset
            disc = (lv * lv).sum(axis=1)
            dist = np.sqrt(disc)
            ldir = lv / np.maximum(dist, F32(1e-9))[:, None]
            visible = shadow_mask(offset, lpos_s, centers, radii) if (
                shadows and light.shadow) else np.ones(len(points), dtype=bool)
            ndotl = np.clip((normal * ldir).sum(axis=1), 0.0, None)
            atten = light.power / np.maximum(disc, F32(0.30))
            half = ldir - view_dir
            half = half / np.maximum(
                np.sqrt((half * half).sum(axis=1)), F32(1e-9))[:, None]
            ndoth = np.clip((normal * half).sum(axis=1), 0.0, None)
            spec = np.power(ndoth, shininess) * specular
            w = ((1.0 - fres) * ndotl * atten)[:, None] * albedo \
                + (0.55 * spec * atten)[:, None] * lcol[None, :]
            acc += w * (lcol[None, :] * visible[:, None].astype(F32))
        col += acc / samples

    # ambient: cool sky above, warm bounce from the wet floor below
    up = np.clip(normal[:, 1] * 0.5 + 0.5, 0.0, 1.0)[:, None]
    ambient = np.array([0.014, 0.019, 0.032], dtype=F32) * up + \
        np.array([0.050, 0.008, 0.010], dtype=F32) * (1.0 - up)
    col += albedo * ambient

    refl_w = np.clip(reflect_amount + (1.0 - reflect_amount) * fres, 0.0, 1.0)
    refl_dir = view_dir - 2.0 * (normal * view_dir).sum(axis=1)[:, None] * normal
    return col, refl_w, norm(refl_dir)


def background(dirs: np.ndarray) -> np.ndarray:
    """Dark studio void with a soft blood glow behind the subject."""
    y = np.clip(dirs[:, 1] * 0.5 + 0.5, 0.0, 1.0)
    horizon = np.array([0.030, 0.022, 0.027], dtype=F32)
    zenith = np.array([0.014, 0.016, 0.026], dtype=F32)
    col = horizon[None, :] * (1.0 - y[:, None]) + zenith[None, :] * y[:, None]
    glow = np.array([0.085, 0.012, 0.015], dtype=F32)
    gdir = np.array([0.10, 0.10, 1.0], dtype=F32)
    gdir /= np.sqrt((gdir * gdir).sum())
    d = np.clip(dirs @ gdir, 0.0, 1.0)
    col += glow[None, :] * (d ** 9)[:, None]
    return col


# --------------------------------------------------------------------------- #
# trace
# --------------------------------------------------------------------------- #
def trace(origins, dirs, spheres, lights, frame: int) -> np.ndarray:
    centers = np.array([s.center for s in spheres], dtype=F32)
    radii = np.array([s.radius for s in spheres], dtype=F32)
    albedo_tbl = np.array([s.albedo for s in spheres], dtype=F32)
    spec_tbl = np.array([s.specular for s in spheres], dtype=F32)
    shin_tbl = np.array([s.shininess for s in spheres], dtype=F32)
    refl_tbl = np.array([s.reflect for s in spheres], dtype=F32)

    t_sp, idx = intersect_spheres(origins, dirs, centers, radii)
    t_pl = intersect_plane(origins, dirs)
    hit_sphere = t_sp < t_pl
    t_hit = np.where(hit_sphere, t_sp, t_pl)
    hit_any = np.isfinite(t_hit)

    rgb = background(dirs)
    sel = np.nonzero(hit_any)[0]
    if sel.size == 0:
        return rgb

    p = origins[sel] + dirs[sel] * t_hit[sel][:, None]
    n = sel.size
    normal = np.zeros((n, 3), dtype=F32)
    albedo = np.zeros((n, 3), dtype=F32)
    spec = np.zeros(n, dtype=F32)
    shin = np.zeros(n, dtype=F32)
    refl = np.zeros(n, dtype=F32)

    sp = hit_sphere[sel]
    if sp.any():
        si = idx[sel][sp]
        normal[sp] = norm(p[sp] - centers[si])
        albedo[sp] = albedo_tbl[si]
        spec[sp] = spec_tbl[si]
        shin[sp] = shin_tbl[si]
        refl[sp] = refl_tbl[si]

    pl = ~sp
    if pl.any():
        normal[pl] = np.array([0.0, 1.0, 0.0], dtype=F32)
        albedo[pl] = floor_albedo(p[pl])
        spec[pl] = PLANE_SPECULAR
        shin[pl] = PLANE_SHININESS
        refl[pl] = PLANE_REFLECT

    direct, refl_w, refl_dir = shade(
        p, normal, dirs[sel], albedo, spec, shin, refl, centers, radii, lights, frame)

    # ---- one bounce -------------------------------------------------------
    refl_o = p + normal * F32(3e-3)
    bounce = background(refl_dir)
    t2_sp, idx2 = intersect_spheres(refl_o, refl_dir, centers, radii)
    t2_pl = intersect_plane(refl_o, refl_dir)
    hit2 = t2_sp < t2_pl
    t2 = np.where(hit2, t2_sp, t2_pl)
    any2 = np.isfinite(t2)
    if any2.any():
        q = np.nonzero(any2)[0]
        p2 = refl_o[q] + refl_dir[q] * t2[q][:, None]
        n2 = np.zeros((len(q), 3), dtype=F32)
        alb2 = np.zeros((len(q), 3), dtype=F32)
        spec2 = np.full(len(q), 0.4, dtype=F32)
        shin2 = np.full(len(q), 200.0, dtype=F32)
        sp2 = hit2[q]
        if sp2.any():
            si2 = idx2[q][sp2]
            n2[sp2] = norm(p2[sp2] - centers[si2])
            alb2[sp2] = albedo_tbl[si2]
            spec2[sp2] = spec_tbl[si2] * 0.7
            shin2[sp2] = shin_tbl[si2]
        pl2 = ~sp2
        if pl2.any():
            n2[pl2] = np.array([0.0, 1.0, 0.0], dtype=F32)
            alb2[pl2] = floor_albedo(p2[pl2]) * 0.65
        d2, _, _ = shade(
            p2, n2, refl_dir[q], alb2, spec2, shin2,
            np.zeros(len(q), dtype=F32), centers, radii, lights, frame, shadows=False)
        bounce[q] = d2 * 0.62

    rgb[sel] = direct + refl_w[:, None] * bounce

    # ---- distance haze ----------------------------------------------------
    fog = 1.0 - np.exp(-np.maximum(t_hit[sel], 0.0) * 0.011)
    bg = background(dirs[sel])
    rgb[sel] = rgb[sel] * (1.0 - fog[:, None]) + bg * fog[:, None]
    return rgb


# --------------------------------------------------------------------------- #
# post
# --------------------------------------------------------------------------- #
def blur(img: np.ndarray, radius: int) -> np.ndarray:
    out = img
    for _ in range(2):
        k = radius * 2 + 1
        pad = np.pad(out, ((radius, radius), (0, 0), (0, 0)), mode="edge")
        acc = np.zeros_like(out)
        for i in range(k):
            acc += pad[i:i + out.shape[0]]
        out = acc / k
        pad = np.pad(out, ((0, 0), (radius, radius), (0, 0)), mode="edge")
        acc = np.zeros_like(out)
        for i in range(k):
            acc += pad[:, i:i + out.shape[1]]
        out = acc / k
    return out


def tonemap(x: np.ndarray) -> np.ndarray:
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)


def post(img: np.ndarray, frame: int = 0) -> np.ndarray:
    img = img * EXPOSURE
    bright = np.clip(img - 1.30, 0.0, None)
    img = img + 0.22 * blur(bright, 10) + 0.12 * blur(bright, 30)
    img = tonemap(img)
    img = np.power(np.clip(img, 0.0, 1.0), 1.0 / 2.2)

    h, w = img.shape[:2]
    nx = (np.arange(w, dtype=F32) / (w - 1)) * 2.0 - 1.0
    ny = (np.arange(h, dtype=F32) / (h - 1)) * 2.0 - 1.0
    r2 = nx[None, :] ** 2 * 0.9 + ny[:, None] ** 2
    vig = np.clip(1.0 - 0.38 * r2, 0.0, 1.0)
    img = img * vig[..., None]
    return img


# --------------------------------------------------------------------------- #
# frames
# --------------------------------------------------------------------------- #
def render_frame(frame: int, scale: float = 1.0) -> np.ndarray:
    sw = int(round(RENDER_WIDTH * scale))
    sh = int(round(RENDER_HEIGHT * scale))

    spheres, lights, cam_pos, target = scene_at(frame)

    acc = np.zeros((sh, sw, 3), dtype=F32)
    rows = 48
    for y0 in range(0, sh, rows):
        y1 = min(y0 + rows, sh)
        dirs = camera_rays(cam_pos, target, sw, sh, y0, y1)
        origins = np.repeat(cam_pos[None, :], dirs.shape[0], axis=0)
        acc[y0:y1] = trace(origins, dirs, spheres, lights, frame).reshape(y1 - y0, sw, 3)
    return post(acc, frame)


def _worker(job) -> str:
    from PIL import Image

    frame, scale, out_dir = job
    img = render_frame(frame, scale)
    lut = (np.clip(img, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    out = Image.fromarray(lut, mode="RGB")
    if out.size != (WIDTH, HEIGHT):
        out = out.resize((WIDTH, HEIGHT), Image.LANCZOS)
    path = os.path.join(out_dir, f"frame_{frame:04d}.png")
    out.save(path, compress_level=3)
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-dir", default="frames")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--only", type=int, default=None)
    ap.add_argument("--jobs", type=int, default=2)
    args = ap.parse_args()

    os.makedirs(args.frames_dir, exist_ok=True)
    if args.only is not None:
        print(_worker((args.only, args.scale, args.frames_dir)))
        return 0

    jobs = [(i, args.scale, args.frames_dir) for i in range(N_FRAMES)]
    with mp.Pool(max(1, args.jobs)) as pool:
        for i, path in enumerate(pool.imap_unordered(_worker, jobs), 1):
            if i % 15 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} {os.path.basename(path)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
