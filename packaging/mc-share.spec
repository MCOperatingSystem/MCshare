Name:           mc-share
Version:        %{?app_version}%{!?app_version:0.1.0}
Release:        1%{?dist}
Summary:        Torrents made easy, with Minecraft world Backup buddies
License:        GPL-2.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/MCOperatingSystem/MCshare
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  cmake
BuildRequires:  ninja-build
BuildRequires:  gcc-c++
BuildRequires:  boost-devel
BuildRequires:  openssl-devel
BuildRequires:  zlib-devel
# Fedora's zlib CMake files insist the static library exists
BuildRequires:  %{_libdir}/libz.a
BuildRequires:  qt6-qtbase-devel
BuildRequires:  qt6-qtbase-private-devel
BuildRequires:  qt6-qtsvg-devel
BuildRequires:  qt6-qttools-devel
BuildRequires:  rb_libtorrent-devel
BuildRequires:  desktop-file-utils
Requires:       qt6-qtsvg
Requires:       python3
Requires:       python3-pyqt6
Requires:       rb_libtorrent-python3
Requires:       python3-cryptography
Recommends:     xdg-user-dirs

%description
MC Share is a qBittorrent fork for MC OS. Clicking a magnet link or .torrent
shows one Download button; sharing a file or folder gives you a link to send.
Backup buddies keeps your Minecraft worlds, encrypted, on a friend's PC.
qBittorrent's full settings are still there under Advanced mode.

%prep
%autosetup

%build
%cmake -G Ninja -DGUI=ON -DWEBUI=OFF -DSTACKTRACE=OFF
%cmake_build

%install
%cmake_install

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/mc-share.desktop
desktop-file-validate %{buildroot}%{_datadir}/applications/mc-share-buddies.desktop

%files
%license COPYING COPYING.GPLv2 COPYING.GPLv3
%doc README.md
%{_bindir}/mc-share
%{_bindir}/mc-share-buddies
%{_datadir}/mc-share-buddies/
%{_datadir}/applications/mc-share.desktop
%{_datadir}/applications/mc-share-buddies.desktop
%config(noreplace) %{_sysconfdir}/xdg/autostart/mc-share-buddies-background.desktop
