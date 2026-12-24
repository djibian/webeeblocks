#!/usr/bin/env bash
set -eu
artifact_dir="${WEBEEBLOCKS_CI_ARTIFACT_DIR:-/workspace/ci-artifacts/runtime-v2-webots}"
mkdir -p "$artifact_dir"
printf 'BROWSER_LAUNCHED args=' >> "$artifact_dir/browser-launch.log"
printf '%q ' "$@" >> "$artifact_dir/browser-launch.log"
printf '\n' >> "$artifact_dir/browser-launch.log"
mode=(--headless=new)
# The integrated file witness requires a real OS picker and trusted input.
# Leave all other browser witnesses on their existing headless treatment.
if [[ "${WEBEEBLOCKS_CI_CHROME_FILE_PICKER:-}" == 1 ]]; then
  mode=(--lang=en-US --ozone-platform=x11)
  printf 'graphical X11 Chrome; DISPLAY=%s\n' "${DISPLAY:-missing}" >> "$artifact_dir/chrome-file-picker-mode.log"
fi
exec /usr/bin/google-chrome \
  "${mode[@]}" \
  --no-sandbox \
  --disable-gpu \
  --disable-dev-shm-usage \
  --disable-background-networking \
  --no-first-run \
  --no-default-browser-check \
  --enable-logging=stderr \
  --v=1 \
  "$@"
