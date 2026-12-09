#!/usr/bin/env bash
# Diagnostic only. Run inside the selected Webots image as root.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive LIBGL_ALWAYS_SOFTWARE=true
shopt -s nullglob
proof=/proof
report=/report

apt_packages() {
  local mode="$1" profile="$2" version="$3"
  shift 3
  local -a packages=(wget ca-certificates "google-chrome-stable=$version")
  case "$profile" in
    chrome) ;;
    chrome-websocket) packages+=(python3-websocket) ;;
    chrome-qt) packages+=(x11-utils python3-pyqt5) ;;
    acquisition) packages+=(python3-websocket x11-utils python3-pyqt5) ;;
    *) return 2 ;;
  esac
  apt-get -y "$mode" "$@" install "${packages[@]}"
}

apt_lists() {
  local file
  for file in /var/lib/apt/lists/*; do
    if [[ -f "$file" && "$file" != */lock ]]; then
      printf '%s\n' "$file"
    fi
  done
}

deb_manifest() {
  cd "$1"
  local -a debs=(*.deb)
  test "${#debs[@]}" -gt 0
  sha256sum -- "${debs[@]}"
}

configure_sources() {
    python3 /scripts/prepare_webots_apt.py
    install -m 0644 "$proof/google.gpg" /usr/share/keyrings/wbb-google.gpg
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
}

case "$1" in
  acquire)
    test "$(dpkg --print-architecture)" = amd64
    sha256sum /var/lib/dpkg/status | tee "$proof/base-status.sha256"
    configure_sources
    rm -f /var/lib/apt/lists/*_InRelease /var/lib/apt/lists/*_Release /var/lib/apt/lists/*_Packages*
    rm -f /var/cache/apt/archives/*.deb
    echo 'PHASE=AUTHENTICATED_INDEX'
    apt-get --error-on=any -o Acquire::http::No-Cache=true -o Acquire::https::No-Cache=true update
    apt-cache policy google-chrome-stable dbus dbus-user-session libdbus-1-3 libcups2
    version="$(apt-cache policy google-chrome-stable | awk '/Candidate:/ {print $2}')"
    [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]]
    printf '%s\n' "$version" > "$proof/version"
    install -d "$proof/lists"
    while IFS= read -r file; do
      cp -- "$file" "$proof/lists/"
    done < <(apt_lists)
    (cd "$proof/lists" && sha256sum -- *) > "$proof/lists.sha256"
    cp "$proof/lists.sha256" "$proof/version" "$proof/base-status.sha256" "$report/"
    for profile in chrome chrome-websocket chrome-qt; do
      apt_packages --download-only "$profile" "$version" --print-uris > "$report/$profile.plan"
    done
    echo 'PHASE=AUTHENTICATED_DOWNLOAD'
    apt_packages --download-only acquisition "$version"
    apt-cache show "google-chrome-stable=$version" \
      | awk '/^(Filename|Size|SHA256): /' > "$report/chrome-origin"
    test "$(wc -l < "$report/chrome-origin")" -eq 3
    for profile in chrome chrome-websocket chrome-qt; do
      install -d "$proof/$profile"
      while IFS= read -r filename; do
        [[ "$filename" =~ ^[a-zA-Z0-9._+%~:-]+\.deb$ ]]
        cp -- "/var/cache/apt/archives/$filename" "$proof/$profile/"
      done < <(awk '$1 ~ /^.https?:/ {print $2}' "$report/$profile.plan")
      deb_manifest "$proof/$profile" > "$proof/$profile.sha256"
      cp "$proof/$profile.sha256" "$report/"
      for file in "$proof/$profile/"*.deb; do
        dpkg-deb --show "$file"
      done > "$report/$profile.debs.tsv"
    done
    ;;
  install)
    profile="$2"
    result="$3"
    echo "PHASE=VERIFY_OFFLINE_INPUTS PROFILE=$profile"
    test "$(dpkg --print-architecture)" = amd64
    test "$(ls /sys/class/net)" = lo
    sha256sum -c "$proof/base-status.sha256"
    cmp "$proof/$profile.sha256" <(deb_manifest "$proof/$profile")
    (cd "$proof/lists" && sha256sum -- * | cmp "$proof/lists.sha256" -)
    configure_sources
    install -d -m 0755 /var/lib/apt/lists /var/cache/apt/archives
    rm -f /var/lib/apt/lists/*_InRelease /var/lib/apt/lists/*_Release /var/lib/apt/lists/*_Packages*
    cp "$proof/lists/"* /var/lib/apt/lists/
    rm -f /var/cache/apt/archives/*.deb
    cp "$proof/$profile/"*.deb /var/cache/apt/archives/
    echo "PHASE=OFFLINE_INSTALL PROFILE=$profile"
    version="$(cat "$proof/version")"
    apt_packages --no-download "$profile" "$version"
    apt-get check
    test -z "$(dpkg --audit)"
    test "$(dpkg-query -W -f='${Version}' google-chrome-stable)" = "$version"
    dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Abbrev}\n' | sort > "$report/$result.installed.tsv"
    sha256sum /opt/google/chrome/chrome > "$report/$result.chrome.sha256"
    google-chrome --version | tee "$report/$result.chrome.version"
    timeout 20s google-chrome --headless --no-sandbox --disable-dev-shm-usage \
      --user-data-dir=/tmp/wbb-chrome-proof --dump-dom 'data:text/html,<title>closure-ok</title>' | grep -F '<title>closure-ok</title>'
    echo "PHASE=OFFLINE_INSTALL_COMPLETE PROFILE=$profile"
    ;;
  export-ubuntu)
    test "$(ls /sys/class/net)" = lo
    install -d /carrier/debs
    cp -a "$proof/lists" /carrier/
    cp "$proof/"{base-status.sha256,lists.sha256,version,google.gpg} /carrier/
    cp "$report/chrome-origin" /carrier/
    for profile in chrome chrome-websocket chrome-qt; do
      cmp "$proof/$profile.sha256" <(deb_manifest "$proof/$profile")
      cp "$proof/$profile.sha256" /carrier/
      for package in "$proof/$profile/"*.deb; do
        if [[ "$(dpkg-deb -f "$package" Package)" != google-chrome-stable ]]; then
          cp "$package" /carrier/debs/
        fi
      done
    done
    ;;
  check)
    cmp "$proof/$2.sha256" <(deb_manifest "$proof/$2")
    ;;
  *) exit 2 ;;
esac
