Name:           mc-share
Version:        %{?app_version}%{!?app_version:0.1.0}
Release:        1%{?dist}
Summary:        Torrents made simple, and Minecraft world backups with a friend
License:        GPL-3.0-or-later
URL:            https://github.com/MCOperatingSystem/MCshare
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  desktop-file-utils
Requires:       python3
Requires:       python3-pyqt6
Requires:       rb_libtorrent-python3
Requires:       python3-cryptography
Recommends:     xdg-user-dirs

%description
Click a magnet link or .torrent and get one Download button. Share a file or
folder and get a link. Backup buddies keep your Minecraft worlds, encrypted, on
a friend's PC and theirs on yours.

%prep
%autosetup

%build

%install
packaging/install.sh %{buildroot}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/mc-share.desktop
desktop-file-validate %{buildroot}%{_sysconfdir}/xdg/autostart/mc-share-background.desktop

%files
%license LICENSE
%doc README.md
%{_bindir}/mc-share
%{_datadir}/mc-share/
%{_datadir}/applications/mc-share.desktop
%config(noreplace) %{_sysconfdir}/xdg/autostart/mc-share-background.desktop
