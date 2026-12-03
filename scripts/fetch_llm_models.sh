#!/usr/bin/env bash
# Download the Ask Elaaj language models straight onto the machine that runs
# them (a server fetches 2.5 GB from Hugging Face in a minute; uploading
# the same file from a home connection takes far longer). Every file is
# verified against a pinned SHA256, so a changed upstream file is refused.
#
#   scripts/fetch_llm_models.sh [name ...]     # default: all listed below
#
# Files land in corpus/cache/models/llm, where docker-compose.prod.yml
# mounts them; pick the active one with LLM_FILE in .env. Re-running skips
# files that are already present and verified, and resumes partial ones.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${LLM_DIR:-$ROOT/corpus/cache/models/llm}
mkdir -p "$DEST"

# name|url|sha256
MODELS=(
  "Qwen3-4B-Instruct-2507-Q4_K_M.gguf|https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf|3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
  "gemma-3-4b-it-Q4_K_M.gguf|https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF/resolve/main/google_gemma-3-4b-it-Q4_K_M.gguf|4996030242583a40aa151ff93f49ed787ac8c25e4120c3ae4588b2e2a7d1ae94"
)

wanted=("$@")
status=0
for entry in "${MODELS[@]}"; do
  IFS='|' read -r name url sum <<<"$entry"
  if [ ${#wanted[@]} -gt 0 ]; then
    keep=0; for w in "${wanted[@]}"; do [ "$w" = "$name" ] && keep=1; done
    [ $keep = 1 ] || continue
  fi
  target="$DEST/$name"
  if [ -f "$target" ] && echo "$sum  $target" | sha256sum -c --quiet - 2>/dev/null; then
    echo "ok       $name (already present, checksum verified)"
    continue
  fi
  echo "fetch    $name"
  curl -L --fail --retry 5 --retry-delay 5 -C - -o "$target.part" "$url"
  if echo "$sum  $target.part" | sha256sum -c --quiet -; then
    mv "$target.part" "$target"
    echo "verified $name"
  else
    echo "MISMATCH $name: checksum differs from the pinned value; file left as $target.part" >&2
    status=1
  fi
done
ls -la "$DEST"
exit $status
