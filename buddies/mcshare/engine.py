# SPDX-License-Identifier: GPL-3.0-or-later
"""The torrent side of MC Share: one libtorrent session for everything.

Kinds of torrents it keeps:
  download   a torrent or magnet link someone opened
  share      a file or folder the user shares (made with "Share")
  backup     this PC's own encrypted world backups (seeded for the buddies)
  buddy:KEY  a buddy's encrypted world backups, kept on this PC
  restore    getting your own backups back from a buddy
Only download and share are shown in the window's lists.
"""

import json
import os
import time

import libtorrent as lt

TRACKERS = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.demonii.com:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://tracker.torrent.eu.org:451/announce",
]


def torrent_id(handle) -> str:
    """The v1 info-hash (stays the same once a hybrid torrent's info arrives); v2 for v2-only."""
    ih = handle.info_hashes()
    return str(ih.v1) if ih.has_v1() else str(ih.v2)


def v1_hex(handle) -> str:
    return str(handle.info_hashes().v1)


class Engine:
    def __init__(self, data_dir: str, listen_port: int = 6881, extra_settings=None):
        self.data_dir = data_dir
        self.resume_dir = os.path.join(data_dir, "resume")
        os.makedirs(self.resume_dir, exist_ok=True)
        self.state_file = os.path.join(data_dir, "torrents.json")
        settings = {
            "user_agent": "MC Share/1.0 libtorrent/" + lt.__version__,
            "listen_interfaces": f"0.0.0.0:{listen_port},[::]:{listen_port}",
            "enable_dht": True,
            "enable_lsd": True,
            "enable_upnp": True,
            "enable_natpmp": True,
            "stop_tracker_timeout": 2,
            "alert_mask": lt.alert.category_t.error_notification
            | lt.alert.category_t.status_notification
            | lt.alert.category_t.storage_notification
            | lt.alert.category_t.dht_notification,
        }
        settings.update(extra_settings or {})
        self.session = lt.session(settings)
        self.handles = {}       # id -> handle
        self.meta = {}          # id -> {"kind", "save_path", "started", "name"}
        self.dht_waiters = {}   # (key bytes, salt bytes) -> [(callback, asked at)]
        self.dht_best = {}      # (key bytes, salt bytes) -> newest (value, seq) so far
        self.listeners = []     # fn(event, id) for "finished", "metadata", "error", "changed"
        self._pending_resume = 0
        self._load()

    # ---- saving and loading -------------------------------------------------------

    def _load(self):
        try:
            with open(self.state_file) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            saved = {}
        for tid, meta in saved.items():
            atp = None
            path = os.path.join(self.resume_dir, tid + ".resume")
            try:
                with open(path, "rb") as f:
                    atp = lt.read_resume_data(f.read())
            except Exception:
                if meta.get("magnet"):
                    atp = lt.parse_magnet_uri(meta["magnet"])
            if atp is None:
                continue
            atp.save_path = meta["save_path"]
            if not meta.get("started"):
                continue  # never got its Download click: forget it
            try:
                h = self.session.add_torrent(atp)
            except Exception:
                continue
            h.unset_flags(lt.torrent_flags.upload_mode)
            self.handles[torrent_id(h)] = h
            self.meta[torrent_id(h)] = meta

    def save(self, wait=False):
        """Writes the list, and asks every torrent for its resume data."""
        out = {}
        for tid, meta in self.meta.items():
            if meta.get("started"):
                out[tid] = meta
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(out, f, indent=1)
        os.replace(tmp, self.state_file)
        for tid, h in self.handles.items():
            if self.meta.get(tid, {}).get("started") and h.is_valid():
                h.save_resume_data(lt.torrent_handle.save_info_dict)
                self._pending_resume += 1
        if wait:
            deadline = time.time() + 5
            while self._pending_resume > 0 and time.time() < deadline:
                self.session.wait_for_alert(500)
                self.pump()

    # ---- adding torrents ----------------------------------------------------------

    def open_link(self, link: str):
        """A magnet link or a .torrent file someone clicked. It connects and fetches the
        torrent's info, but nothing is downloaded until start_download()."""
        if link.startswith("magnet:"):
            atp = lt.parse_magnet_uri(link)
            magnet = link
        else:
            if link.startswith("file://"):
                from urllib.parse import unquote, urlparse
                link = unquote(urlparse(link).path)
            atp = lt.add_torrent_params()
            atp.ti = lt.torrent_info(link)
            magnet = None
        atp.save_path = os.path.join(self.data_dir, "incoming")
        atp.flags |= lt.torrent_flags.upload_mode
        atp.flags &= ~lt.torrent_flags.auto_managed
        atp.flags &= ~lt.torrent_flags.paused
        h = self.session.add_torrent(atp)
        tid = torrent_id(h)
        if tid in self.meta and self.meta[tid].get("started"):
            return tid, True   # already downloading or shared
        if not magnet and h.torrent_file():
            magnet = lt.make_magnet_uri(h.torrent_file())
        self.handles[tid] = h
        self.meta[tid] = {"kind": "download", "save_path": atp.save_path, "started": False,
                          "magnet": magnet}
        return tid, False

    def start_download(self, tid: str, save_path: str):
        h = self.handles[tid]
        meta = self.meta[tid]
        os.makedirs(save_path, exist_ok=True)
        if os.path.realpath(save_path) != os.path.realpath(meta["save_path"]):
            h.move_storage(save_path)
        meta.update(save_path=save_path, started=True, added=time.time())
        h.unset_flags(lt.torrent_flags.upload_mode)
        h.set_flags(lt.torrent_flags.auto_managed)
        self.save()

    def add_magnet(self, magnet_or_ih: str, save_path: str, kind: str):
        """Adds a torrent that starts right away (backups)."""
        if not magnet_or_ih.startswith("magnet:"):
            magnet_or_ih = "magnet:?xt=urn:btih:" + magnet_or_ih
        atp = lt.parse_magnet_uri(magnet_or_ih)
        atp.save_path = save_path
        os.makedirs(save_path, exist_ok=True)
        h = self.session.add_torrent(atp)
        tid = torrent_id(h)
        self.handles[tid] = h
        self.meta[tid] = {"kind": kind, "save_path": save_path, "started": True,
                          "magnet": magnet_or_ih, "added": time.time()}
        self.save()
        return tid

    def seed(self, torrent_data: bytes, save_path: str, kind: str):
        """Seeds a torrent whose files are already in save_path."""
        atp = lt.add_torrent_params()
        atp.ti = lt.torrent_info(lt.bdecode(torrent_data))
        atp.save_path = save_path
        h = self.session.add_torrent(atp)
        tid = torrent_id(h)
        self.handles[tid] = h
        self.meta[tid] = {"kind": kind, "save_path": save_path, "started": True,
                          "magnet": lt.make_magnet_uri(atp.ti), "added": time.time()}
        self.save()
        return tid

    def remove(self, tid: str, delete_files=False):
        h = self.handles.pop(tid, None)
        self.meta.pop(tid, None)
        if h is not None and h.is_valid():
            self.session.remove_torrent(h, lt.session.delete_files if delete_files else 0)
        try:
            os.remove(os.path.join(self.resume_dir, tid + ".resume"))
        except OSError:
            pass
        self.save()

    def cancel(self, tid: str):
        """Closes a link that never got its Download click."""
        if tid in self.meta and not self.meta[tid].get("started"):
            self.remove(tid, delete_files=False)

    # ---- reading --------------------------------------------------------------------

    def status(self, tid: str):
        h = self.handles.get(tid)
        if h is None or not h.is_valid():
            return None
        return h.status()

    def ids(self, kind=None):
        return [t for t, m in self.meta.items() if kind is None or m["kind"] == kind]

    def files_of(self, tid: str):
        """(path inside the torrent, size) of every real file, once the info is known."""
        h = self.handles.get(tid)
        ti = h.torrent_file() if h is not None and h.is_valid() else None
        if ti is None:
            return None
        fs = ti.files()
        out = []
        for i in range(fs.num_files()):
            if fs.file_flags(i) & lt.file_storage.flag_pad_file:
                continue
            out.append((fs.file_path(i).replace(os.sep, "/"), fs.file_size(i)))
        return out

    def magnet(self, tid: str):
        h = self.handles.get(tid)
        if h is not None and h.is_valid() and h.torrent_file():
            return lt.make_magnet_uri(h.torrent_file())
        return self.meta.get(tid, {}).get("magnet")

    # ---- DHT pointers (BEP 44) -------------------------------------------------------

    def dht_put(self, public: bytes, secret: bytes, salt: bytes, value: bytes):
        self.session.dht_put_mutable_item(secret, public, value, salt)

    def dht_get(self, public: bytes, salt: bytes, callback):
        """callback(bytes value or None, seq) when an answer comes."""
        self.dht_waiters.setdefault((public, salt), []).append((callback, time.time()))
        self.dht_best.setdefault((public, salt), (None, -1))
        self.session.dht_get_mutable_item(public, salt)

    # ---- alerts ----------------------------------------------------------------------

    def _emit(self, event, tid):
        for fn in list(self.listeners):
            fn(event, tid)

    def pump(self):
        for a in self.session.pop_alerts():
            if isinstance(a, lt.save_resume_data_alert):
                self._pending_resume -= 1
                try:
                    tid = torrent_id(a.handle)
                    data = lt.write_resume_data_buf(a.params)
                    with open(os.path.join(self.resume_dir, tid + ".resume"), "wb") as f:
                        f.write(data)
                except Exception:
                    pass
            elif isinstance(a, lt.save_resume_data_failed_alert):
                self._pending_resume -= 1
            elif isinstance(a, lt.torrent_finished_alert):
                self._emit("finished", torrent_id(a.handle))
            elif isinstance(a, lt.metadata_received_alert):
                self._emit("metadata", torrent_id(a.handle))
            elif isinstance(a, lt.torrent_error_alert):
                self._emit("error", torrent_id(a.handle))
            elif isinstance(a, lt.dht_mutable_item_alert):
                key = (_alert_key(a), _b(a.salt))
                try:
                    value = a.item
                except RuntimeError:  # libtorrent 2.0: nothing found
                    value = None
                seq = getattr(a, "seq", 0)
                if isinstance(value, dict):  # libtorrent 2.0: the whole item
                    seq = value.get("seq", seq)
                    value = value.get("value")
                if isinstance(value, str):
                    value = value.encode("utf-8", "surrogateescape")
                elif not isinstance(value, bytes):
                    value = None
                if key in self.dht_best and value and seq >= self.dht_best[key][1]:
                    self.dht_best[key] = (value, seq)
                if a.authoritative:
                    self._answer(key)
        # a get that never hears back from enough nodes: take what came after 30 seconds
        now = time.time()
        for key in list(self.dht_waiters):
            if all(now - t >= 30 for _cb, t in self.dht_waiters[key]):
                self._answer(key)

    def _answer(self, key):
        value, seq = self.dht_best.pop(key, (None, -1))
        for cb, _t in self.dht_waiters.pop(key, []):
            cb(value, seq)

    def close(self):
        self.save(wait=True)


def _b(x):
    """libtorrent 2.0 gives some byte strings as str, 2.1 as bytes."""
    if isinstance(x, str):
        return x.encode("utf-8", "surrogateescape")
    return bytes(x)


def _alert_key(a):
    try:
        return _b(a.key)
    except UnicodeDecodeError:
        # libtorrent 2.0 can't hand the raw key to Python, but its message shows it in hex
        import re
        m = re.search(r"key=([0-9a-f]{64})", a.message())
        return bytes.fromhex(m.group(1)) if m else b""


def make_torrent(path: str, trackers=True, comment=None):
    """A .torrent of a file or folder (the path itself is the torrent's name)."""
    path = os.path.abspath(path.rstrip("/"))
    fs = lt.file_storage()
    lt.add_files(fs, path)
    if fs.num_files() == 0:
        raise ValueError("There's nothing to share in that folder.")
    ct = lt.create_torrent(fs)
    if trackers:
        for i, t in enumerate(TRACKERS):
            ct.add_tracker(t, i)
    ct.set_creator("MC Share")
    if comment:
        ct.set_comment(comment)
    lt.set_piece_hashes(ct, os.path.dirname(path))
    return lt.bencode(ct.generate())


def magnet_of(torrent_data: bytes, name=True) -> str:
    return lt.make_magnet_uri(lt.torrent_info(lt.bdecode(torrent_data)))
