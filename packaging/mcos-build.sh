#!/usr/bin/bash
# Builds MC Share's package for this system from this code: the MCOS Store's "Build from
# source" (see mcos-build.json). Same steps as .github/workflows/build.yml.
# Needs MCOS_SYSTEM (rpm, deb or pacman), MCOS_VERSION and MCOS_OUT.
set -euo pipefail
root=$(cd "$(dirname -- "$0")/.." && pwd)
version=${MCOS_VERSION:?} out=${MCOS_OUT:?}
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$root"
case ${MCOS_SYSTEM:?} in
    pacman)
        cp packaging/arch/PKGBUILD "$work/"
        sed -i "s/^pkgver=.*/pkgver=$version/" "$work/PKGBUILD"
        # nodeps: the Python parts are only needed to run it; installing pulls them in
        (cd "$work" && MC_SHARE_SRC="$root" makepkg --nodeps --noconfirm -f)
        cp "$work"/*.pkg.tar.zst "$out/" ;;
    rpm)
        # Fedora's zlib CMake files name libz.a (zlib-ng-compat-static); CMake only checks it's there
        [ -e /usr/lib64/libz.a ] || { echo "missing /usr/lib64/libz.a (zlib-ng-compat-static)" >&2; exit 1; }
        mkdir -p "$work"/{SOURCES,SPECS,BUILD,RPMS,SRPMS}
        tar --exclude=./.git --exclude=./out --transform "s|^\.|mc-share-$version|" \
            -czf "$work/SOURCES/mc-share-$version.tar.gz" .
        rpmbuild -bb --define "_topdir $work" --define "app_version $version" \
            --define "debug_package %{nil}" packaging/mc-share.spec
        cp "$work"/RPMS/*/mc-share-*.rpm "$out/" ;;
    deb)
        rm -rf out /tmp/deb-build
        packaging/debian/build-deb.sh "$version"
        cp out/mc-share_"$version"-1_*.deb "$out/" ;;
    *) echo "unknown system: $MCOS_SYSTEM" >&2; exit 2 ;;
esac
ls -l "$out"
