#!/usr/bin/env bash
# Recreate the README preview from the two published, frame-aligned videos.
set -eu
cd "$(dirname "$0")/.."
sample=showcase/recordings/rollout_20261128_133107_214ae2
"${FFMPEG:-ffmpeg}" -v error -y -t 11 -i "$sample/global.mp4" -t 11 -i "$sample/wrist.mp4" \
  -filter_complex "[0:v]fps=8,scale=320:240:flags=area,hqdn3d=3:3:6:6[g];[1:v]fps=8,scale=320:240:flags=area,hqdn3d=3:3:6:6[w];[g][w]hstack,drawbox=x=319:y=0:w=2:h=ih:color=0x091725:t=fill,split[a][b];[a]palettegen=max_colors=64:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" \
  -loop 0 -final_delay 12 media/so101-dual.gif
