#!/usr/bin/bash
# Runs a script inside Arch Linux ARM (aarch64), for the ARM Arch package: Arch itself has
# no ARM image, so this takes Arch Linux ARM's own system files (checked against their
# signing key) and starts them with docker. Needs an ARM machine (ubuntu-24.04-arm).
# Usage: arch-arm.sh SCRIPT    (runs as root in this repository's folder, mounted at /src)
set -euo pipefail
script=$1
key=68B3537F39A313B3E574D06777193F152BDBE6A6   # Arch Linux ARM Build System
file=ArchLinuxARM-aarch64-latest.tar.gz
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for f in "$file" "$file.sig"; do
    curl -fsSL --retry 5 --retry-all-errors -o "$work/$f" "http://os.archlinuxarm.org/os/$f"
done
export GNUPGHOME=$work/gnupg
mkdir -m 700 "$GNUPGHOME"
for server in hkps://keyserver.ubuntu.com hkps://keys.openpgp.org; do
    gpg --batch --keyserver "$server" --recv-keys "$key" && break
done
# only that key's signature counts
gpg --batch --status-fd 1 --verify "$work/$file.sig" "$work/$file" | grep -q "^\[GNUPG:\] VALIDSIG .*$key"
docker import --platform linux/arm64 "$work/$file" arch-linux-arm >/dev/null
rm -f "$work/$file"
docker run --rm -v "$PWD:/src" -w /src arch-linux-arm bash -euo pipefail -c '
    # no kernel in a container, and pacman'\''s own sandbox does not work in one
    sed -i "s/^#\?DisableSandbox.*//; s/^CheckSpace/#CheckSpace/; s/^\[options\]/[options]\nDisableSandbox/" /etc/pacman.conf
    pacman-key --init && pacman-key --populate archlinuxarm
    pacman -R --noconfirm linux-aarch64 linux-firmware >/dev/null 2>&1 || true
    pacman -Syu --noconfirm --needed base-devel
    export PKGEXT=.pkg.tar.zst   # (theirs is .xz; the MCOS Store looks for .zst, like Arch makes)
    '"$script"
