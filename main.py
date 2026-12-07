#!/usr/bin/env python3
"""Astral Age Sprint entrypoint.

Copies the keyframe sheet (keyframes.jpg, made from video.mp4 with the
competition's exact ffmpeg commands) to $MAKEFUN_OUTPUT_DIR/entry.png
(default /output/entry.png) and prints that path.
"""

import os
import shutil


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, "keyframes.jpg")
    if not os.path.isfile(src):
        raise SystemExit(f"missing keyframe sheet: {src}")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(src, out)
    print(out)


if __name__ == "__main__":
    main()
