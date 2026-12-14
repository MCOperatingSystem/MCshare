#!/usr/bin/bash
# Builds MC Share's .deb (Debian, Ubuntu) into out/.  Usage: build-deb.sh VERSION
set -euo pipefail
version=$1
root=$(mktemp -d)
chmod 755 "$root"
packaging/install.sh "$root"
install -Dm644 LICENSE "$root/usr/share/doc/mc-share/copyright"
mkdir -p "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CONTROL
Package: mc-share
Version: $version-1
Architecture: all
Maintainer: MC OS <noreply@github.com>
Depends: python3, python3-pyqt6, python3-libtorrent, python3-cryptography
Recommends: xdg-user-dirs
Section: net
Priority: optional
Homepage: https://github.com/MCOperatingSystem/MCshare
Description: Torrents made simple, and Minecraft world backups with a friend
 Click a magnet link or .torrent and get one Download button. Share a file or
 folder and get a link. Backup buddies keep your Minecraft worlds, encrypted,
 on a friend's PC and theirs on yours.
CONTROL
cat > "$root/DEBIAN/postinst" <<'POST'
#!/bin/sh
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
POST
chmod 755 "$root/DEBIAN/postinst"
mkdir -p out
dpkg-deb --root-owner-group --build "$root" "out/mc-share_${version}-1_all.deb"
rm -rf "$root"
