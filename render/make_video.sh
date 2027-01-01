#!/bin/sh
# Encode rendered frames into the committed MP4.
#
#   render/make_video.sh [FRAMES_DIR] [OUT.mp4]
#
# FRAMES_DIR holds either `frame_0000.png` (render/render_scene.py) or
# `frame_0000.ppm` (blood/scene3d.blood). Defaults: `frames` and
# `video/blood-scene-3d.mp4`. Override the encoder with FFMPEG=/path/to/ffmpeg.
set -eu

frames=${1:-frames}
out=${2:-video/blood-scene-3d.mp4}
ffmpeg=${FFMPEG:-ffmpeg}
fps=30

[ -d "$frames" ] || { echo "make_video: no frame dir: $frames" >&2; exit 1; }

if [ -f "$frames/frame_0000.ppm" ]; then
    pattern="$frames/frame_%04d.ppm"
elif [ -f "$frames/frame_0000.png" ]; then
    pattern="$frames/frame_%04d.png"
else
    echo "make_video: no frame_0000.ppm or frame_0000.png in $frames" >&2
    exit 1
fi

mkdir -p "$(dirname "$out")"

"$ffmpeg" -hide_banner -loglevel warning -y \
    -framerate "$fps" -i "$pattern" \
    -vf "format=yuv420p" \
    -c:v libx264 -preset slow -crf 18 \
    -movflags +faststart \
    "$out"

# A single still for the README / video preview.
"$ffmpeg" -hide_banner -loglevel warning -y \
    -i "$out" -vf "select=eq(n\,74),scale=960:-1" -frames:v 1 -update 1 \
    "$(dirname "$out")/blood-scene-3d-poster.jpg"

echo "make_video: wrote $out and $(dirname "$out")/blood-scene-3d-poster.jpg"
