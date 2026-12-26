# MC Share

Torrents made easy, for MC OS, other Linux systems and Windows. MC Share is a fork of
[qBittorrent](https://github.com/qbittorrent/qBittorrent) 5.3.1, with **Backup buddies** for
Minecraft worlds. All the credit for the torrent client goes to the qBittorrent team; their
README is in [README.qBittorrent.md](README.qBittorrent.md), and it's GPL like qBittorrent.

## Made so nobody can mess it up

- **Click a magnet link or a .torrent file:** you see what it is, how big it is, where it
  goes, and one **Download** button. That's all.
- **Share a file / Share a folder:** you get a link to send, with a Copy button. MC Share
  asks first, never shares hidden files, and refuses to share your whole home folder, system
  folders or hidden settings folders (where passwords and keys live).
- **One window, three tabs:** Downloads, Shared by me (with upload speed and how many people
  are getting it) and Backup buddies. Simple mode is the default: plain buttons, no settings. Right-click has only Open folder,
  Copy link and Remove; Remove keeps the files unless you tick the box.
- Everything keeps going when the window is closed (it stays in the tray), there's no
  waiting line, and shared things stay shared until you remove them.
- **Advanced mode** (MC Share menu) brings back every qBittorrent setting, after a warning.
- MC Share has its own settings (`~/.config/MC Share`), so a real qBittorrent next to it is
  left alone.

## At home: fast, no internet needed

- **On my network tab**: things other PCs on the same Wi-Fi or router share show up there with a Download
  button. No link to send around. When you share, "Show it on this network too" is ticked by default; untick it,
  or right-click a shared item later and pick Hide from PCs on my network. The checkbox at the bottom of the tab
  turns it off completely.
- **Pasted links find the PC next door**: every unfinished download asks the home network "who has this?" every
  15 seconds, and a PC that has it connects straight away. Works with the internet down.
- **Full speed between PCs at home**: no speed limits for local PCs, and connections MC Share starts use TCP
  (uTP managed ~15 MB/s on a test LAN; TCP over 200 MB/s). Tested: 1 GB between two PCs in ~4 s, internet off.
- How: small UDP broadcasts on port 47870, only to and from private network addresses (192.168.x, 10.x, ...).
  The port is above 1024, so Fedora's default firewall lets it in (BitTorrent's own Local Peer Discovery uses
  6771, which that firewall blocks).

## On a phone

`phone/` is MC Share for Android (the .apk on the Releases page, kept up to date by MCOS Updater): open links and
.torrent files, share files from the phone, and get what the PCs at home share. Finished downloads stop sharing by
themselves and everything waits for Wi-Fi, to save battery and data. Backup buddies stays on the PC, where the worlds are.
It runs libtorrent through [libtorrent4j](https://github.com/aldenml/libtorrent4j).

## Backup buddies (Minecraft worlds only)

Pair with a friend: your Minecraft worlds are kept on their PC, and theirs on yours, by
themselves. Only world files (level.dat, regions, player data, stats, advancements,
datapacks) from the MCOS launcher, Prism, ATLauncher, MultiMC and `~/.minecraft`; nothing
else can be added, so a password file can't end up on a friend's PC. Encrypted, so your
buddy can't open them; works when one PC is off (it catches up later); deleted worlds stay
30 days; a recovery code gets them back on a new PC. It's the Backup buddies tab in MC Share;
the backups themselves run in a small background service (`mc-share-buddies`) that MC Share
starts, and that also starts at login once you have a buddy. See [buddies/](buddies/).

## Install

MCOS Store, or the [releases](https://github.com/MCOperatingSystem/MCshare/releases):
`.pkg.tar.zst` (Arch), `.rpm` (MC OS, Fedora), `.deb` (Debian 13+, Ubuntu 25.04+).

- **Windows 10 and 11:** `mc-share-…-windows-setup.exe`, or `windows-arm64-setup.exe` for a PC with an ARM processor
  (like a Snapdragon laptop).
- **Mac, not tested:** `mc-share-…-mac-apple-silicon-untested.dmg`, or `mac-intel` for an Intel Mac. Nobody has tried it
  on a real Mac, so parts of it may not work. Needs macOS 15. The first time, allow it in System Settings > Privacy &
  Security.

## Building

`cmake -B build -G Ninja -DGUI=ON -DWEBUI=OFF && cmake --build build` (see INSTALL for
qBittorrent's requirements). Every merge to `main` publishes a release by itself.

## Icon

MC Share uses the desktop theme's `folder-publicshare` icon until it has its own.

## Build from source (MCOS Store)

`mcos-build.json` lists the build tools per system, and `packaging/mcos-build.sh` builds the
package (the MCOS Store's Advanced mode "Build from source" runs it; CI uses it too).
