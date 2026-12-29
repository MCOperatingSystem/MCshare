# Builds out\mc-share-VERSION-windows-setup.exe (GitHub Actions, windows-latest), or
# out\mc-share-VERSION-windows-arm64-setup.exe on a PC with an ARM processor (windows-11-arm).
# Needs Qt (QT_ROOT_DIR), Visual Studio's compiler in PATH and Python 3.13.
param([string]$Version = "0.0.0")
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$arm = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -eq "Arm64"
$arch = if ($arm) { "arm64" } else { "x64" }
Set-Location (Resolve-Path "$PSScriptRoot\..\..")
if (-not (Test-Path vcpkg)) { git clone -q --depth 1 https://github.com/microsoft/vcpkg }
vcpkg\bootstrap-vcpkg.bat -disableMetrics
vcpkg\vcpkg.exe install --triplet "$arch-windows-mcshare" --host-triplet "$arch-windows-mcshare" --overlay-triplets=packaging/vcpkg `
  libtorrent openssl zlib boost-circular-buffer boost-multi-index
cmake -S . -B build-win -G Ninja -DCMAKE_BUILD_TYPE=Release -DGUI=ON -DWEBUI=OFF -DSTACKTRACE=OFF -DMSVC_RUNTIME_DYNAMIC=ON `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD\vcpkg\scripts\buildsystems\vcpkg.cmake" "-DVCPKG_TARGET_TRIPLET=$arch-windows-mcshare" `
  "-DVCPKG_HOST_TRIPLET=$arch-windows-mcshare" "-DVCPKG_OVERLAY_TRIPLETS=$PWD\packaging\vcpkg" "-DCMAKE_PREFIX_PATH=$env:QT_ROOT_DIR"
cmake --build build-win

$app = "dist-app\MC Share"
New-Item -ItemType Directory -Force $app | Out-Null
Copy-Item "build-win\MC Share.exe" $app
& "$env:QT_ROOT_DIR\bin\windeployqt.exe" --release --no-compiler-runtime --no-opengl-sw --no-system-d3d-compiler "$app\MC Share.exe"
# Windows' C++ library, next to the program: its own installer would need an administrator
Copy-Item (Get-ChildItem "$env:VCToolsRedistDir\$arch\Microsoft.VC*.CRT\*.dll") $app

# Backup buddies with its own Python. libtorrent for Python doesn't exist for Windows on ARM, so there
# this small part is made for Intel and AMD, which Windows runs as well
$py = if ($env:BUDDIES_PYTHON) { $env:BUDDIES_PYTHON } else { "python" }
& $py -m pip install --disable-pip-version-check -q pyinstaller PyQt6 cryptography libtorrent
& $py -m PyInstaller --noconfirm --clean --distpath build-buddies --workpath build-buddies\work packaging\buddies.spec
Copy-Item -Recurse build-buddies\buddies "$app\buddies"

$PSNativeCommandUseErrorActionPreference = $false
if ($env:MCOS_SIGN) { & $env:MCOS_SIGN $app "$app\buddies" }
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { choco install innosetup -y --no-progress }
$for = if ($arm) { "/DArm64" } else { "/DX64" }
$sign = if ($env:MCOS_ISCC) { @("/DSign", $env:MCOS_ISCC) } else { @() }
& $iscc @sign "/DAppVersion=$Version" $for packaging\windows\app.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Get-ChildItem out
