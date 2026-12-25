#!/bin/sh
# Run refine.py in N parallel Blender processes, then join their parts.  usage: refine.sh <blender> <python> [N]
B="$1"; PY="$2"; N="${3:-5}"; cd "$(dirname "$0")/.."
rm -f build/body/refined.*.npz
i=0; while [ $i -lt $N ]; do "$B" -b -P pipeline/refine.py -- $i/$N 2>&1 | grep -E "^\[|Error|Traceback" & i=$((i+1)); done; wait
"$PY" - "$N" <<'P'
import sys, numpy as np
out = {}
for i in range(int(sys.argv[1])):
    d = np.load(f"build/body/refined.{i}.npz"); out.update({k: d[k] for k in d.files})
np.savez("build/body/refined.npz", **out); print(f"[refine] joined {len(out) // 2} muscles")
P
rm -f build/body/refined.[0-9]*.npz
