#!/usr/bin/env bash
# Recreate the README preview from the two published, frame-aligned videos.
set -eu
cd "$(dirname "$0")/.."
sample=showcase/recordings/rollout_20261128_133107_214ae2
"${FFMPEG:-ffmpeg}" -v error -y -t 11 -i "$sample/global.mp4" -t 11 -i "$sample/wrist.mp4" \
  -filter_complex "[0:v]fps=8,scale=320:240:flags=area[g];[1:v]fps=8,scale=320:240:flags=area[w];[g][w]hstack,drawbox=x=319:y=0:w=2:h=ih:color=0x091725:t=fill,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" \
  -loop 0 -final_delay 12 media/duck-rollout.gif
