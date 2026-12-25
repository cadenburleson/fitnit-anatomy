#!/bin/sh
# Build the anatomy model from source/bodyparts3d/ into dist/ (what the apps ship) and data/muscles.json, data/clips.json.
#
#   ./build.sh [first-stage 1-8]      (default 1; about 3 minutes from the start)
#
#   1 model      muscles the source lacks, modelled from their attachments              (Python)
#   2 refine     every muscle rebuilt as a clean, closed, smooth surface                (Blender, parallel)
#   3 fields     fibre direction, tendons, bellies, athletic bulk                       (Python)
#   4 landmarks  joint centres from the bones                                           (Python)
#   5 skin       skin weights, colours, occlusion, LODs                                 (Python)
#   6 rig        the 54-bone armature                                                   (Blender)
#   7 animate    solve the 12 clips of pipeline/clips.py on this rig                    (Blender)
#   8 export     GLBs, metadata, compression, dist/                                     (Blender + node)
#
# New clip or changed pose: ./build.sh 7.  Changed text or exercise mapping only: npm run build:data
# Python packages: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# Intermediate files go to build/body/. Set BLENDER= or PYTHON= if they are not found, JOBS= for the refine stage.
set -e
cd "$(dirname "$0")"
if [ -z "$BLENDER" ]; then
  if [ -x /Applications/Blender.app/Contents/MacOS/Blender ]; then BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
  elif [ -x "$HOME/tools/blender/blender-5.2.0-linux-x64/blender" ]; then BLENDER="$HOME/tools/blender/blender-5.2.0-linux-x64/blender"
  else BLENDER=blender; fi
fi
if [ -z "$PYTHON" ]; then
  if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; else PYTHON=python3; fi
fi
FROM="${1:-1}"
if [ "$FROM" -le 5 ] && ! "$PYTHON" -c "import numpy, scipy, trimesh, fast_simplification, embreex" 2>/dev/null; then
  echo "Missing Python packages. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2; exit 1
fi
LOG=build/body/last_blender.log
filter() { grep -E "^\[|Error|Traceback|File \"" | cut -c1-600 || true; }
run_b() { "$BLENDER" -b --factory-startup -P "$1" > "$LOG" 2>&1 || true; filter < "$LOG"; ! grep -q "^Traceback" "$LOG"; }
mkdir -p build/body
if [ "$FROM" -le 1 ]; then "$PYTHON" pipeline/model_missing.py; fi
if [ "$FROM" -le 2 ]; then sh pipeline/refine.sh "$BLENDER" "$PYTHON" "${JOBS:-6}"; fi
if [ "$FROM" -le 3 ]; then "$PYTHON" pipeline/fields.py; fi
if [ "$FROM" -le 4 ]; then "$PYTHON" pipeline/landmarks.py; fi
if [ "$FROM" -le 5 ]; then "$PYTHON" pipeline/skin.py; fi
if [ "$FROM" -le 6 ]; then run_b pipeline/rig.py; fi
if [ "$FROM" -le 7 ]; then run_b pipeline/animate.py; fi
if [ "$FROM" -le 8 ]; then
  run_b pipeline/export.py
  node scripts/pack.mjs
  python3 pipeline/metadata.py
  node scripts/optimize.mjs
  node scripts/assemble.mjs
fi
