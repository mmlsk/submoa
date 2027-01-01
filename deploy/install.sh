#!/usr/bin/env bash
# Install or update the live space on a Debian 12+ or Ubuntu 24.04+ server.
#
#   sudo bash install.sh           newest release
#   sudo bash install.sh v2.0.0    a given release, also to go back
#   sudo COPY=folder bash install.sh    start with a copy from `submoa backup`
#
# Running it again updates the code and never touches the data in
# /var/lib/submoa. Guide: docs/server.md
set -euo pipefail

REPO=${SUBMOA_REPO:-https://github.com/mmlsk/submoa.git}
CODE=/opt/submoa
DATA=/var/lib/submoa

[ "$(id -u)" = 0 ] || { echo "Run it with sudo" >&2; exit 1; }
command -v systemctl >/dev/null || { echo "This needs systemd" >&2; exit 1; }

if ! command -v git >/dev/null || ! command -v python3 >/dev/null \
    || [ ! -e /usr/share/zoneinfo/America/New_York ]; then
  apt-get update -q
  apt-get install -qy --no-install-recommends git python3 tzdata ca-certificates
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || { echo "This needs Python 3.11 or newer" >&2; exit 1; }

WANTED=${1:-$(git ls-remote --tags --refs --sort=-v:refname "$REPO" 'v*' \
  | head -n1 | sed 's|.*refs/tags/||')}
[ -n "$WANTED" ] || { echo "No release found in $REPO" >&2; exit 1; }

id submoa >/dev/null 2>&1 \
  || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin submoa
install -d -o submoa -g submoa -m 700 "$DATA"

# The new code is complete before the old one is replaced.
NEW=$(mktemp -d /opt/submoa.XXXXXX)
trap 'rm -rf "$NEW"' EXIT
git -c advice.detachedHead=false clone -q --depth 1 --branch "$WANTED" \
  "$REPO" "$NEW"
chmod -R go=rX "$NEW"
systemctl stop submoa 2>/dev/null || true
rm -rf "$CODE"
mv "$NEW" "$CODE"
trap - EXIT

cat > /usr/local/bin/submoa <<'W'
#!/bin/sh
# The submoa command on this server. systemd starts and stops it.
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
as() { runuser -u submoa -- env PYTHONDONTWRITEBYTECODE=1 \
  python3 /opt/submoa/submoa "$@" --home /var/lib/submoa; }
case "${1:-}" in
  start|restart) systemctl "$1" submoa ;;
  stop) systemctl stop submoa; as stop ;;
  "") exec python3 /opt/submoa/submoa ;;
  *) as "$@" ;;
esac
W
chmod 755 /usr/local/bin/submoa

install -m 644 "$CODE/deploy/submoa.service" /etc/systemd/system/submoa.service
systemctl daemon-reload
systemctl enable -q submoa
if [ -n "${COPY:-}" ]; then
  rm -rf "$DATA/incoming"
  cp -r "$COPY" "$DATA/incoming"
  chown -R submoa:submoa "$DATA/incoming"
  submoa restore "$DATA/incoming"
  rm -rf "$DATA/incoming"
fi
systemctl start submoa

for _ in $(seq 60); do
  if submoa status 2>/dev/null | grep -q ' is running'; then
    submoa status
    exit 0
  fi
  sleep 1
done
echo "It did not start. See: journalctl -u submoa -n 50" >&2
exit 1
