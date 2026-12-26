#!/bin/bash
# Builds "dist/MC Share.app" with everything inside: libtorrent and OpenSSL (vcpkg), Qt, and the Backup
# buddies service with its own Python. Needs Qt (QT_ROOT_DIR), cmake, ninja and Python 3.13. The Mac kit
# (MCOS-store/mac-kit) signs it, tries it and packs it.
set -euo pipefail
version=$1
cd "$(dirname "$0")/../.."
arch=$(uname -m)
[[ $arch == x86_64 ]] && triplet=x64-osx-mcshare || triplet=arm64-osx-mcshare
[[ -d vcpkg ]] || git clone -q --depth 1 https://github.com/microsoft/vcpkg
vcpkg/bootstrap-vcpkg.sh -disableMetrics > /dev/null
vcpkg/vcpkg install --triplet "$triplet" --overlay-triplets=packaging/vcpkg \
    libtorrent openssl zlib boost-circular-buffer boost-multi-index
cmake -S . -B build-mac -G Ninja -DCMAKE_BUILD_TYPE=Release -DGUI=ON -DWEBUI=OFF -DSTACKTRACE=OFF \
    -DCMAKE_TOOLCHAIN_FILE="$PWD/vcpkg/scripts/buildsystems/vcpkg.cmake" -DVCPKG_TARGET_TRIPLET="$triplet" \
    -DVCPKG_OVERLAY_TRIPLETS="$PWD/packaging/vcpkg" -DCMAKE_PREFIX_PATH="$QT_ROOT_DIR" \
    -DCMAKE_OSX_DEPLOYMENT_TARGET=15.0 -DCMAKE_OSX_ARCHITECTURES="$arch" \
    -DMC_SHARE_VERSION="$(grep -oE '^[0-9]+\.[0-9]+\.[0-9]+' <<<"$version")"
cmake --build build-mac -- -k 0   # (every mistake at once: this takes long)
rm -rf dist-app && mkdir dist-app
cp -R "build-mac/MC Share.app" dist-app/
"$QT_ROOT_DIR/bin/macdeployqt" "dist-app/MC Share.app"

python3 -m pip install --disable-pip-version-check -q pyinstaller PyQt6 cryptography libtorrent
python3 -m PyInstaller --noconfirm --clean --distpath build-buddies --workpath build-buddies/work packaging/buddies.spec
cp -R build-buddies/buddies "dist-app/MC Share.app/Contents/Resources/buddies"
# where the kit looks (this repository's own dist/ holds qBittorrent's files, so only the app goes there)
rm -rf "dist/MC Share.app"
mv "dist-app/MC Share.app" dist/

# the service answers, with the libtorrent and the encryption it needs
service="dist/MC Share.app/Contents/Resources/buddies/mc-share-buddies"
XDG_DATA_HOME=$(mktemp -d) "$service" --service &
python3 packaging/ask-buddies.py
wait
