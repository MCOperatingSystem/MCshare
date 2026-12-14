#!/usr/bin/bash
# Puts MC Share's files into a package root.  Usage: install.sh ROOT
set -euo pipefail
root=$1
install -Dm755 src/mc-share "$root/usr/bin/mc-share"
install -Dm644 -t "$root/usr/share/mc-share/mcshare" src/mcshare/*.py
install -Dm644 data/mc-share.desktop "$root/usr/share/applications/mc-share.desktop"
install -Dm644 data/mc-share-background.desktop "$root/etc/xdg/autostart/mc-share-background.desktop"
