# MC Share

Torrents made easy, for MC OS (and other Linux systems). MC Share is a fork of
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

## Building

`cmake -B build -G Ninja -DGUI=ON -DWEBUI=OFF && cmake --build build` (see INSTALL for
qBittorrent's requirements). Every merge to `main` publishes a release by itself.

## Icon

MC Share uses the desktop theme's `folder-publicshare` icon until it has its own.

## Build from source (MCOS Store)

`mcos-build.json` lists the build tools per system, and `packaging/mcos-build.sh` builds the
package (the MCOS Store's Advanced mode "Build from source" runs it; CI uses it too).
