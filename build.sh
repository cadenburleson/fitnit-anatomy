#!/bin/sh
# Build the anatomy model from source/own/ into dist/ (what the apps ship) and data/muscles.json, data/clips.json.
#
#   ./build.sh [first-stage 1-8]      (default 1; about 3 minutes from the start)
#
#   1 prep       import source/own/body_v2.glb, orient, scale to 1.75 m                (Blender)
#   2 lods       decimate high/mobile, bake ambient occlusion                          (Blender)
#   3 landmarks  joint centres from the surface                                        (python3)
#   4 skin       skin weights on the full surface, transferred to the LODs             (python3)
#   5 rig        armature + bind                                                       (Blender)
#   6 animate    solve the 12 clips of pipeline/clips.py on this rig                   (Blender)
#   7 labels     muscle labels from source/own/labels onto the LODs                    (python3)
#   8 export     per-muscle GLBs + clips, metadata, compress, assemble dist/           (Blender + node)
#
# New muscle labels (pipeline/split writes source/own/labels): ./build.sh 7
# New clip or changed pose: ./build.sh 6.  Changed text or exercise mapping only: npm run build:data
# Intermediate files go to build/body/. Set BLENDER=/path/to/blender if it is not found.
set -e
cd "$(dirname "$0")"
if [ -z "$BLENDER" ]; then
  if [ -x /Applications/Blender.app/Contents/MacOS/Blender ]; then BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
  elif [ -x "$HOME/tools/blender/blender-5.2.0-linux-x64/blender" ]; then BLENDER="$HOME/tools/blender/blender-5.2.0-linux-x64/blender"
  else BLENDER=blender; fi
fi
FROM="${1:-1}"
LOG=build/body/last_blender.log
filter() { grep -E "^\[|Error|Traceback|File \"" | cut -c1-600 || true; }
run_b() { "$BLENDER" -b --factory-startup -P "$1" > "$LOG" 2>&1 || true; filter < "$LOG"; ! grep -q "^Traceback" "$LOG"; }
mkdir -p build/body
[ "$FROM" -le 1 ] && run_b pipeline/prep.py
[ "$FROM" -le 2 ] && run_b pipeline/lods.py
[ "$FROM" -le 3 ] && python3 pipeline/landmarks.py
[ "$FROM" -le 4 ] && python3 pipeline/skin.py
[ "$FROM" -le 5 ] && run_b pipeline/rig.py
[ "$FROM" -le 6 ] && run_b pipeline/animate.py
[ "$FROM" -le 7 ] && python3 pipeline/labels.py
if [ "$FROM" -le 8 ]; then
  run_b pipeline/export.py
  python3 pipeline/metadata.py
  node scripts/optimize.mjs
  node scripts/assemble.mjs
fi
exit 0
