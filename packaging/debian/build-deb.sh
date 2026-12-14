#!/usr/bin/bash
# Builds MC Share's .deb (Debian 13 and newer, Ubuntu 25.04 and newer) into out/.
# Run in a Debian container with the build tools installed.  Usage: build-deb.sh VERSION
set -euo pipefail
version=$1
cmake -S . -B /tmp/deb-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    -DGUI=ON -DWEBUI=OFF -DSTACKTRACE=OFF
cmake --build /tmp/deb-build
root=$(mktemp -d)
chmod 755 "$root"
DESTDIR="$root" cmake --install /tmp/deb-build
strip "$root/usr/bin/mc-share"
install -Dm644 COPYING "$root/usr/share/doc/mc-share/copyright"
# the libraries mc-share links to, as Debian package names
work=$(mktemp -d)
mkdir -p "$work/debian"
printf 'Source: mc-share\n\nPackage: mc-share\nArchitecture: any\n' > "$work/debian/control"
(cd "$work" && dpkg-shlibdeps -O "$root/usr/bin/mc-share") > "$work/deps"
libs=$(sed -n 's/^shlibs:Depends=//p' "$work/deps")
mkdir -p "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CONTROL
Package: mc-share
Version: $version-1
Architecture: $(dpkg --print-architecture)
Maintainer: MC OS <noreply@github.com>
Depends: $libs, qt6-svg-plugins | libqt6svg6, python3, python3-pyqt6, python3-libtorrent, python3-cryptography
Recommends: xdg-user-dirs
Section: net
Priority: optional
Homepage: https://github.com/MCOperatingSystem/MCshare
Description: Torrents made easy, with Minecraft world Backup buddies
 MC Share is a qBittorrent fork for MC OS. Clicking a magnet link or .torrent
 shows one Download button; sharing a file or folder gives you a link to send.
 Backup buddies keeps your Minecraft worlds, encrypted, on a friend's PC.
 qBittorrent's full settings are still there under Advanced mode.
CONTROL
mkdir -p out
dpkg-deb --root-owner-group --build "$root" "out/mc-share_${version}-1_$(dpkg --print-architecture).deb"
rm -rf "$root" "$work"
