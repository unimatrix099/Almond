#!/usr/bin/env bash
# fetch-rco-1214.sh [DEST] - DeepSeek-V4.1-Flash-1214 as the engine runs it (2026-12-15):
#
#   DEST/DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS-0000{1..7}-of-00007.gguf   249 GB, AtomicChat's GSQ-RCO IQ2_XXS
#       (the October RCO layouts with a 1214 importance matrix; shard 3 is the IQ4_NL Engram table, which
#       --engram reads in place)
#   local/rco-1214-meta/meta.gguf   the geometry overlay (tools/v41/ds41_pack_meta.py; it is in the repo, rebuilt
#                                   here only when missing)
#
# The pack is in llama.cpp's upstream layout; the engine reads it through DS41_META (docs/ds4/V41_EXACT_FAST.md,
# "DeepSeek-V4.1-Flash-1214").  The image encoder is a separate item (local/fetch.sh deepseek-vision).
#
# Resumable (aria2c -c); every shard is checked against the repository's SHA256SUMS.  Env: CONN=4, DRY_RUN=1.
set -euo pipefail
export LC_ALL=C LANG=C
HERE=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:-$HERE/models/rco-1214-iq2xxs}
REPO=AtomicChat/DeepSeek-V4.1-Flash-1214-GSQ-RCO-GGUF
BASE=https://huggingface.co/$REPO/resolve/main
CONN=${CONN:-4}
DRY_RUN=${DRY_RUN:-0}
STEM=DeepSeek-V4.1-Flash-1214-GSQ-RCO-IQ2_XXS
mkdir -p "$DEST"
if [ "$DRY_RUN" = 1 ]; then
    echo "get    $REPO IQ2_XXS/$STEM-0000{1..7}-of-00007.gguf (249 GB) into $DEST"
    exit 0
fi
{
    for i in 1 2 3 4 5 6 7; do echo "$BASE/IQ2_XXS/$STEM-0000$i-of-00007.gguf"; echo "  out=$STEM-0000$i-of-00007.gguf"; done
    for f in SHA256SUMS chat_template.jinja; do echo "$BASE/$f"; echo "  out=$f"; done
} > "$DEST/urls.txt"
( cd "$DEST" && aria2c -c -x"$CONN" -s"$CONN" -j2 -k4M --file-allocation=none --console-log-level=warn \
      --summary-interval=120 -i urls.txt )
( cd "$DEST" && grep "  IQ2_XXS/" SHA256SUMS | sed 's#IQ2_XXS/##' | sha256sum -c - )
META=$HERE/local/rco-1214-meta/meta.gguf
[ -s "$META" ] || python3 "$HERE/tools/v41/ds41_pack_meta.py" --pack "$DEST/$STEM-00001-of-00007.gguf" \
    --ref-keys "$HERE/local/rco-iq2xxs-meta/geometry-keys.json" --out "$META"
echo "DeepSeek-V4.1-Flash-1214: ready in $DEST"
