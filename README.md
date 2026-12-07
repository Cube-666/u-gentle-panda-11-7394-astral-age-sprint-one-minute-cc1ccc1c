# Astral Age — One Minute of Star Magic

[![make.fun · u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/Cube-666/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/Cube-666/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A 64-second vertical pilot for an 80s New Age space-magic fantasy series,
generated end to end by one program. A hooded traveller with a crescent
staff crosses nebula skies, a chrome geometry garden, a crystal field and
a ringed-planet dawn, raises a triple sigil spell, meets a constellation
dragon, steps through the Star Gate, and returns for the episode title.

Everything is original and made by the code in this repo: fractal-noise
nebulae, airbrushed chrome gradients, glowing sigil rings, faceted
crystals, the traveller character, and a synthesized synth-pad score.
No stock footage, no borrowed art or music, no real people.

## Files

- `video.mp4` — the pilot: 1080×1920, 64 s, H.264 video + AAC audio.
- `make_video.py` — the generator that draws every frame and synthesizes
  the score, then encodes with ffmpeg.
- `keyframes.jpg` — the 8-still sheet made from `video.mp4` with the
  competition's exact ffmpeg commands.
- `main.py` — copies `keyframes.jpg` to `$MAKEFUN_OUTPUT_DIR/entry.png`
  (default `/output/entry.png`) and prints that path.

## Regenerate

```sh
python3 make_video.py   # needs numpy, Pillow, ffmpeg
```

Then rebuild the sheet from the fresh video:

```sh
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)
for i in 0 1 2 3 4 5 6 7; do
  T=$(awk -v i=$i -v d="$D" 'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }')
  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \
    -vf "scale=248:441:force_original_aspect_ratio=decrease,pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png
done
ffmpeg -v error -y -i still-%d.png -vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 keyframes.jpg
```

Entered in [Astral Age Sprint: One Minute of Star Magic](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
on make.fun. Referral: `k11s2hyb`.
