# MC Share

Torrents made simple, for MC OS (and any Linux with KDE, GNOME and others).

- **Click a magnet link or a .torrent file:** you see what it is, where it goes, and one **Download** button. That's all.
- **Share:** pick a file or a folder and you get a link to send. People download it from your PC while MC Share runs.
- **Backup buddies:** pair with a friend and your Minecraft worlds are kept on their PC, and theirs on yours, by themselves.

## Backup buddies

- Each of you types the other's **buddy code** (Backup buddies tab). Nothing else to set up.
- **Only Minecraft worlds, by design.** MC Share finds the worlds of the MCOS launcher, Prism Launcher, ATLauncher, MultiMC and the plain `~/.minecraft` itself, and from each world it takes only the files a world is made of (`level.dat`, region files, player data, stats, advancements, datapacks). There is no way to add other files or folders, so a text file with passwords can never end up on a friend's PC, even if it's put in a world folder.
- **Encrypted.** Your buddy only gets encrypted files (AES-256-GCM) that they can't open.
- **When a PC is off**, nothing is lost: the newest backup goes over the next time both PCs are on, and your buddy keeps the last full copy until then. If none of your buddies has picked up your worlds for a week, MC Share tells you.
- A world you delete stays in the backup for 30 days. **Put back** adds a copy next to your worlds; nothing is overwritten.
- **New PC?** "Get my worlds back on a new PC" with your **recovery code** (write it down) and a buddy's code.
- Each buddy can use up to 50 GB on your PC (changeable).

How it works: each PC seeds its encrypted world files as a torrent and puts a small signed note in the BitTorrent DHT (BEP 44) saying which torrent is newest; the buddy answers with its own signed note saying which one it has. No server of anyone's is involved.

## Install

Get it in the **MCOS Store**, or from the [releases](https://github.com/MCOperatingSystem/MCshare/releases): `.pkg.tar.zst` (Arch), `.rpm` (MC OS, Fedora), `.deb` (Debian, Ubuntu). It needs Python 3, PyQt6, libtorrent's Python bindings and python-cryptography.

## Releases

Every merge to `main` publishes a release by itself (the newest version's last number + 1). For a bigger step, make the release (e.g. `v0.2.0`) on GitHub's Releases page; the packages are added to it.

## Icon

MC Share uses the theme's `folder-publicshare` icon until it has its own.
