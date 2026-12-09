#!/usr/bin/env bash
# Install one locked profile from authenticated acquisition bytes, without any mirror.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive LIBGL_ALWAYS_SOFTWARE=true
closure=/closure
profile="$1"
version="$(cat "$closure/version")"
case "$profile" in
  chrome) extras=() ;;
  chrome-websocket) extras=(python3-websocket) ;;
  chrome-qt) extras=(x11-utils python3-pyqt5) ;;
  *) exit 2 ;;
esac
test "$(dpkg --print-architecture)" = amd64
test "$(ls /sys/class/net)" = lo
sha256sum -c "$closure/base-status.sha256"
(cd "$closure/lists" && sha256sum -- * | cmp "$closure/lists.sha256" -)
python3 /inputs/prepare_webots_apt.py
install -d -m 0755 /var/lib/apt/lists /var/cache/apt/archives
rm -f /var/lib/apt/lists/*_InRelease /var/lib/apt/lists/*_Release /var/lib/apt/lists/*_Packages*
cp -a "$closure/lists/." /var/lib/apt/lists/
install -m 0644 "$closure/google.gpg" /usr/share/keyrings/wbb-google.gpg
printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/wbb-google.gpg] https://dl.google.com/linux/chrome/deb/ stable main' \
  > /etc/apt/sources.list.d/wbb-google.list
cat > /etc/apt/preferences.d/wbb-google <<'PREF'
Package: google-chrome-stable
Pin: origin dl.google.com
Pin-Priority: 500

Package: *
Pin: origin dl.google.com
Pin-Priority: -1
PREF
archives="$(mktemp -d /tmp/wbb-browser-archives.XXXXXXXX)"
trap 'rm -rf -- "$archives"' EXIT
while read -r hash filename; do
  [[ "$hash" =~ ^[0-9a-f]{64}$ && "$filename" =~ ^[A-Za-z0-9._+%~:-]+\.deb$ ]]
  if [[ "$filename" == "google-chrome-stable_${version}_amd64.deb" ]]; then
    source=/inputs/chrome.deb
  else
    source="$closure/debs/$filename"
  fi
  cp -- "$source" "$archives/$filename"
done < "$closure/$profile.sha256"
(cd "$archives" && sha256sum -- *.deb | cmp "$closure/$profile.sha256" -)
# Preserve the original two package selections with the same recommendation policy.
apt-get -y --no-download -o "Dir::Cache::archives=$archives" install \
  --no-install-recommends wget ca-certificates "${extras[@]}"
apt-get -y --no-download -o "Dir::Cache::archives=$archives" install /inputs/chrome.deb
apt-get check
test -z "$(dpkg --audit)"
test "$(dpkg-query -W -f='${Version}' google-chrome-stable)" = "$version"
install -d /opt/webeeblocks-ci
sha256sum /inputs/chrome.deb | sed 's@/inputs/chrome.deb@/tmp/google-chrome.deb@' \
  > /opt/webeeblocks-ci/chrome-deb.sha256
