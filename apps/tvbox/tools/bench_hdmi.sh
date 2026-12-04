#!/bin/sh
# HDMI render benchmark: zero-copy hardware decode at 720p and 1080p, TV mode 720p or 1080p.
cd ~/.cache/tvbox-bench
G="--vo=gpu --gpu-context=drm --drm-device=/dev/dri/card0 --hwdec=v4l2m2m"
B="python3 /tmp/bench_mpv.py 20"
for f in dQw4w9WgXcQ-136-720p25.mp4 aqz-KE-bpKQ-298-720p60.mp4; do
  echo "== $f"
  $B $f $G --drm-mode=1920x1080
  $B $f $G --drm-mode=1280x720
  $B $f $G --drm-mode=1920x1080 --gpu-hwdec-interop=drmprime-overlay
done
for f in dQw4w9WgXcQ-137-1080p25.mp4 aqz-KE-bpKQ-299-1080p60.mp4; do
  echo "== $f"
  $B $f $G --drm-mode=1280x720 --hwdec-extra-frames=2
  $B $f $G --drm-mode=1920x1080 --hwdec-extra-frames=2 --swapchain-depth=2
done
