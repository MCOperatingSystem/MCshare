# SPDX-License-Identifier: GPL-3.0-or-later
"""Backup buddies: two friends' PCs keep each other's Minecraft worlds.

How it works
  * Each PC packs its worlds (only world files, see worlds.py) into encrypted files in
    ~/.local/share/mc-share/backup/mcshare-backup/ and seeds them as one torrent.
  * Where that torrent is, is put in the DHT as a small signed note under the PC's
    buddy code (BEP 44). Only the owner can sign it, so nobody can slip a buddy
    something else.
  * A buddy's PC reads the notes of the people *it* added, downloads the newest
    torrent into ~/.local/share/mc-share/buddies/<code>/ and keeps the last full copy
    until a newer one is complete. It answers with its own signed note ("I have
    backup X"), which is how the owner knows the worlds are safe.
  * When one PC is off, nothing is lost: the notes are put again every 30 minutes,
    and the copy moves over the next time both PCs are on. A world deleted on the
    owner's PC stays in the backup for 30 days.
  * The buddy only ever has encrypted files and can't open them; the recovery code
    (the owner's secret seed) brings the worlds back on a new PC.
"""

import json
import os
import queue
import shutil
import threading
import time

from . import keys, system
from . import worlds as W
from .engine import make_torrent

POINTER_SALT = b"mcs1-backup"
TORRENT_NAME = "mcshare-backup"
REPUBLISH = 30 * 60
CHECK_BUDDIES = 5 * 60
SCAN_EVERY = 10 * 60
SETTLE = 120                  # a world must be untouched this long before it's packed
KEEP_GONE = 30 * 24 * 3600    # deleted worlds stay in the backup this long
WARN_AFTER = 7 * 24 * 3600
DEFAULT_QUOTA_GB = 50
ASK_AGAIN = 60                # when a buddy's PC wasn't found while getting worlds back


def ack_salt(owner_key: bytes) -> bytes:
    # text only: libtorrent 2.0 hands salts to Python as str
    return b"mcs1-ack-" + owner_key[:16].hex().encode()


def folder_size(path):
    total = 0
    for root, _d, names in os.walk(path):
        for n in names:
            try:
                total += os.path.getsize(os.path.join(root, n))
            except OSError:
                pass
    return total


class Buddies:
    def __init__(self, engine, data_dir: str, home: str = W.HOME):
        self.engine = engine
        self.data_dir = data_dir
        self.home = home
        self.state_file = os.path.join(data_dir, "buddies.json")
        self.identity = keys.Identity.load_or_create(os.path.join(data_dir, "identity.key"))
        self.own_dir = os.path.join(data_dir, "backup")
        self.backup_dir = os.path.join(self.own_dir, TORRENT_NAME)
        self.buddies_dir = os.path.join(data_dir, "buddies")
        os.makedirs(self.backup_dir, exist_ok=True)
        self.lock = threading.Lock()
        self.results = queue.Queue()
        self.busy = False          # packing or hashing in the background
        self.busy_text = ""
        self.last_scan = 0
        self.last_check = 0
        self.listeners = []        # fn() when something to show changed
        self.notices = []          # (title, text) for the tray
        self.state = {"buddies": [], "own": {}, "index": {}, "quota_gb": DEFAULT_QUOTA_GB}
        try:
            with open(self.state_file) as f:
                self.state.update(json.load(f))
        except (OSError, ValueError):
            pass
        engine.listeners.append(self._on_engine)

    # ---- state -------------------------------------------------------------------------

    def save(self):
        with self.lock:
            data = json.dumps(self.state, indent=1)
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as f:
            f.write(data)
        os.replace(tmp, self.state_file)

    def changed(self):
        self.save()
        for fn in list(self.listeners):
            fn()

    @property
    def buddies(self):
        return self.state["buddies"]

    def buddy(self, key_hex):
        return next((b for b in self.buddies if b["key"] == key_hex), None)

    # ---- pairing -----------------------------------------------------------------------

    def add_buddy(self, name: str, code: str):
        key = keys.decode_code(code)
        if key == self.identity.public:
            raise keys.BadCode("That's your own buddy code. Ask your friend for theirs.")
        if self.buddy(key.hex()):
            raise keys.BadCode("You already added that buddy.")
        self.buddies.append({"name": name.strip() or "Buddy", "key": key.hex(), "added": time.time(),
                             "their_ack": None, "their_ack_seen": 0, "holding": {}})
        self.last_check = 0
        self.last_scan = 0
        self.changed()
        self.tick()

    def remove_buddy(self, key_hex: str):
        b = self.buddy(key_hex)
        if not b:
            return
        for tid in self.engine.ids("buddy:" + key_hex):
            self.engine.remove(tid)
        shutil.rmtree(os.path.join(self.buddies_dir, key_hex), ignore_errors=True)
        self.buddies.remove(b)
        self.changed()

    def rename_buddy(self, key_hex: str, name: str):
        b = self.buddy(key_hex)
        if b and name.strip():
            b["name"] = name.strip()
            self.changed()

    # ---- the loop (called about once a minute, and when something happens) ------------

    def tick(self):
        self._take_results()
        if not self.buddies:
            return
        now = time.time()
        r = self.state.get("restoring") or {}
        if r.get("here") and now - r["last_try"] > 2:
            self._put_back()
        elif r.get("error") and now - r.get("asked", now) > ASK_AGAIN:
            self._ask_for_backup(self.buddy(r["buddy"]))   # (their PC may be on by now)
        if not self.busy and now - self.last_scan > SCAN_EVERY:
            self.last_scan = now
            self.busy = True
            self.busy_text = "Looking for changed worlds…"
            threading.Thread(target=self._scan_and_pack, daemon=True).start()
        own = self.state["own"]
        if own.get("ih") and now - own.get("published", 0) > REPUBLISH:
            self._publish_pointer()
        if now - self.last_check > CHECK_BUDDIES:
            self.last_check = now
            for b in self.buddies:
                self._check_buddy(b)
        for b in self.buddies:
            if now - b.get("ack_published", 0) > REPUBLISH:
                self._publish_ack(b)
        self._warn_if_old()

    def check_now(self):
        self.last_check = 0
        self.last_scan = 0
        self.state["own"]["published"] = 0
        for b in self.buddies:
            b["ack_published"] = 0
        self.tick()

    # ---- my worlds -> my backup torrent ------------------------------------------------

    def _scan_and_pack(self):
        try:
            result = self._scan_and_pack_inner()
        except Exception as e:  # noqa: BLE001 - shown to the user, tried again later
            result = ("error", str(e))
        self.results.put(result)

    def _scan_and_pack_inner(self):
        key = self.identity.backup_key
        found = W.find_worlds(self.home, skip=[self.data_dir])
        with self.lock:
            index = json.loads(json.dumps(self.state["index"]))
        now = time.time()
        changed = False
        seen = set()
        for world in found:
            wid = self.identity.world_file_id(world.path)
            seen.add(wid)
            entry = index.get(wid)
            files = world.files()
            fp = world.fingerprint(files)
            if entry and entry.get("fp") == fp:
                if entry.get("gone"):
                    entry["gone"] = None
                    changed = True
                continue
            if world.in_use() or now - world.newest_change(files) < SETTLE:
                continue  # being played: next time
            self.busy_text = f"Packing {world.label}…"
            name = f"{wid}-{fp[:12]}.mcsb"
            W.pack_world(world, os.path.join(self.backup_dir, name), key, files)
            if entry and entry.get("file") and entry["file"] != name:
                _rm(os.path.join(self.backup_dir, entry["file"]))
            index[wid] = {"label": world.label, "path": world.path, "file": name, "fp": fp,
                          "time": now, "size": os.path.getsize(os.path.join(self.backup_dir, name)),
                          "gone": None}
            changed = True
        for wid, entry in list(index.items()):
            if wid in seen:
                continue
            if not entry.get("gone"):
                entry["gone"] = now
                changed = True
            elif now - entry["gone"] > KEEP_GONE:
                _rm(os.path.join(self.backup_dir, entry["file"]))
                del index[wid]
                changed = True
        if not changed and self.state["own"].get("ih"):
            return ("same", None)
        if not index:
            return ("empty", None)
        # one index file per backup, so a buddy's older copy stays whole while a newer one comes
        for n in os.listdir(self.backup_dir):
            if n.startswith("index-") or n.endswith(".part"):
                _rm(os.path.join(self.backup_dir, n))
        W.write_encrypted_json(os.path.join(self.backup_dir, f"index-{int(now)}.mcsb"),
                               {"v": 1, "time": now, "worlds": index}, key)
        keep = {e["file"] for e in index.values()} | {f"index-{int(now)}.mcsb"}
        for n in os.listdir(self.backup_dir):
            if n not in keep:
                _rm(os.path.join(self.backup_dir, n))
        self.busy_text = "Getting the backup ready to send…"
        data = make_torrent(self.backup_dir)
        return ("torrent", (index, data))

    def _take_results(self):
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                return
            self.busy = False
            self.busy_text = ""
            if kind == "error":
                self.state["own"]["error"] = value
            elif kind == "torrent":
                index, data = value
                own = self.state["own"]
                for tid in self.engine.ids("backup"):
                    self.engine.remove(tid)
                tid = self.engine.seed(data, self.own_dir, "backup")
                h = self.engine.handles[tid]
                with self.lock:
                    self.state["index"] = index
                own.update(ih=str(h.info_hashes().v1), tid=tid, time=time.time(),
                           size=sum(e["size"] for e in index.values()), error=None, published=0)
                self._publish_pointer()
                for b in self.buddies:
                    self._check_buddy(b)
            elif kind == "empty":
                self.state["own"]["error"] = None
            self.changed()

    def _publish_pointer(self):
        own = self.state["own"]
        value = json.dumps({"v": 1, "ih": own["ih"], "t": int(time.time()),
                            "size": own.get("size", 0)}, separators=(",", ":")).encode()
        self.engine.dht_put(self.identity.public, self.identity.dht_secret, POINTER_SALT, value)
        own["published"] = time.time()
        self.save()

    # ---- buddies' backups on this PC ---------------------------------------------------

    def _check_buddy(self, b):
        key = bytes.fromhex(b["key"])
        self.engine.dht_get(key, POINTER_SALT, lambda v, s, b=b: self._got_pointer(b, v))
        self.engine.dht_get(key, ack_salt(self.identity.public), lambda v, s, b=b: self._got_ack(b, v))

    def _got_pointer(self, b, value):
        if b not in self.buddies or not value:
            return
        try:
            ptr = json.loads(value)
            ih = str(ptr["ih"]).lower()
            size = int(ptr.get("size", 0))
            int(ih, 16)
        except (ValueError, KeyError, TypeError):
            return
        b["seen"] = max(b.get("seen", 0), int(ptr.get("t", 0)))
        hold = b.setdefault("holding", {})
        if ih in (hold.get("ih"), hold.get("pending")):
            self.changed()
            return
        quota = self.state.get("quota_gb", DEFAULT_QUOTA_GB) * 1e9
        folder = os.path.join(self.buddies_dir, b["key"])
        os.makedirs(folder, exist_ok=True)
        free = shutil.disk_usage(folder).free
        if size > quota or size > free - 2e9:
            hold["full"] = True
            self.changed()
            self._publish_ack(b)
            return
        hold["full"] = False
        if hold.get("pending_tid"):
            self.engine.remove(hold["pending_tid"])
        hold["pending"] = ih
        hold["pending_tid"] = self.engine.add_magnet(ih, folder, "buddy:" + b["key"])
        self.changed()
        self._publish_ack(b)

    def _on_engine(self, event, tid):
        if event == "finished":
            for b in self.buddies:
                hold = b.get("holding") or {}
                if hold.get("pending_tid") == tid:
                    self._buddy_copy_done(b)
            if self.engine.meta.get(tid, {}).get("kind") == "restore":
                self._restore_done(tid)

    def _buddy_copy_done(self, b):
        hold = b["holding"]
        if hold.get("tid") and hold["tid"] != hold["pending_tid"]:
            self.engine.remove(hold["tid"])
        keep = {p for p, _s in (self.engine.files_of(hold["pending_tid"]) or [])}
        folder = os.path.join(self.buddies_dir, b["key"])
        sub = os.path.join(folder, TORRENT_NAME)
        if keep and os.path.isdir(sub):
            for n in os.listdir(sub):
                if f"{TORRENT_NAME}/{n}" not in keep:
                    _rm(os.path.join(sub, n))
        hold.update(ih=hold.pop("pending"), tid=hold.pop("pending_tid"), time=time.time(),
                    size=folder_size(folder))
        self._publish_ack(b)
        self.changed()

    def _publish_ack(self, b):
        hold = b.get("holding") or {}
        st = "full" if hold.get("full") else "downloading" if hold.get("pending") else "ok"
        progress = 0
        if hold.get("pending_tid"):
            s = self.engine.status(hold["pending_tid"])
            progress = int(s.progress * 100) if s else 0
        value = json.dumps({"v": 1, "ih": hold.get("ih", ""), "t": int(time.time()), "st": st,
                            "want": hold.get("pending", ""), "p": progress},
                           separators=(",", ":")).encode()
        self.engine.dht_put(self.identity.public, self.identity.dht_secret,
                            ack_salt(bytes.fromhex(b["key"])), value)
        b["ack_published"] = time.time()

    def _got_ack(self, b, value):
        if b not in self.buddies or not value:
            return
        try:
            ack = json.loads(value)
        except ValueError:
            return
        b["their_ack"] = ack
        b["their_ack_seen"] = time.time()
        b["seen"] = max(b.get("seen", 0), int(ack.get("t", 0)))
        if ack.get("ih") and ack["ih"] == self.state["own"].get("ih"):
            self.state["own"]["confirmed"] = time.time()
            b["confirmed"] = time.time()
        self.changed()

    # ---- what to show ------------------------------------------------------------------

    def my_status(self, b):
        """One line about my worlds on this buddy's PC."""
        name = b["name"]
        own = self.state["own"]
        ack = b.get("their_ack")
        if not own.get("ih"):
            return "No worlds backed up yet." if not self.busy else self.busy_text
        if not ack:
            return f"Waiting for {name} to add your buddy code (or for {name}'s PC to come online)."
        offline = time.time() - b.get("seen", 0) > 2 * 3600
        if ack.get("st") == "full" and ack.get("ih") != own["ih"]:
            return f"{name}'s PC doesn't have room for your worlds."
        if ack.get("ih") == own["ih"]:
            return f"All your worlds are backed up on {name}'s PC."
        if ack.get("want") == own["ih"] and not offline:
            return f"Sending your worlds to {name}… {ack.get('p', 0)}%"
        if offline:
            since = time.strftime("%d %b %H:%M", time.localtime(b.get("seen", 0)))
            older = " They have an older backup." if ack.get("ih") else ""
            return f"{name}'s PC has been off since {since}. Your worlds go over next time it's on.{older}"
        return f"Waiting for {name}'s PC to pick up your newest worlds."

    def their_status(self, b):
        """One line about this buddy's worlds kept on my PC."""
        hold = b.get("holding") or {}
        name = b["name"]
        if hold.get("full"):
            return f"Not enough room here for {name}'s worlds."
        if hold.get("pending_tid"):
            s = self.engine.status(hold["pending_tid"])
            pct = int(s.progress * 100) if s else 0
            peers = s.num_peers if s else 0
            if not peers:
                return f"Getting {name}'s newest worlds when {name}'s PC is on… {pct}%"
            return f"Getting {name}'s newest worlds… {pct}%"
        if hold.get("ih"):
            return f"Keeping {_size(hold.get('size', 0))} of {name}'s worlds (encrypted, only {name} can open them)."
        return f"Nothing from {name} yet."

    def last_confirmed(self):
        return self.state["own"].get("confirmed", 0)

    def _warn_if_old(self):
        own = self.state["own"]
        if not own.get("ih"):
            return
        last = max(own.get("confirmed", 0), min(b["added"] for b in self.buddies))
        if time.time() - last > WARN_AFTER and time.time() - own.get("warned", 0) > 24 * 3600:
            own["warned"] = time.time()
            self.notices.append(("Your worlds aren't backed up",
                                 "None of your backup buddies has picked up your worlds in a week. "
                                 "Ask a buddy to turn their PC on."))

    # ---- getting worlds back -----------------------------------------------------------

    def backed_up_worlds(self):
        with self.lock:
            index = dict(self.state["index"])
        out = []
        for wid, e in index.items():
            if os.path.exists(os.path.join(self.backup_dir, e["file"])):
                out.append(dict(e, id=wid))
        out.sort(key=lambda e: e["label"].lower())
        return out

    def restore_world(self, wid: str):
        """Unpacks one world next to where it was (never over it). Returns the folder."""
        e = self.state["index"][wid]
        saves = os.path.dirname(e["path"])
        if not os.path.isdir(saves):
            # (a new PC) the plain Minecraft folder: every launcher can import from it
            saves = os.path.join(self.home, *system.PLAIN_SAVES)
            os.makedirs(saves, exist_ok=True)
        base = os.path.basename(e["path"]) + " (restored " + time.strftime("%Y-%m-%d") + ")"
        target = os.path.join(saves, base)
        n = 2
        while os.path.exists(target):
            target = os.path.join(saves, f"{base} {n}")
            n += 1
        W.unpack_world(os.path.join(self.backup_dir, e["file"]), target, self.identity.backup_key)
        return target

    def recover(self, recovery_code: str, buddy_name: str, buddy_code: str):
        """New PC: become the old PC again and fetch its backup from a buddy."""
        seed = keys.decode_code(recovery_code)
        buddy_key = keys.decode_code(buddy_code)
        if seed != self.identity.seed:
            self.identity = keys.Identity(seed)
            self.identity.save(os.path.join(self.data_dir, "identity.key"))
            for tid in self.engine.ids("backup"):
                self.engine.remove(tid)
            self.state["own"] = {}
            self.state["index"] = {}
        if not self.buddy(buddy_key.hex()):
            self.buddies.append({"name": buddy_name.strip() or "Buddy", "key": buddy_key.hex(),
                                 "added": time.time(), "their_ack": None, "their_ack_seen": 0,
                                 "holding": {}})
        self.state["restoring"] = {"buddy": buddy_key.hex(), "since": time.time()}
        self.changed()
        self._ask_for_backup(self.buddy(buddy_key.hex()))

    def _ask_for_backup(self, b):
        if b is None or "restoring" not in self.state:
            return
        self.state["restoring"]["asked"] = time.time()
        self.engine.dht_get(bytes.fromhex(b["key"]), ack_salt(self.identity.public),
                            lambda v, s: self._recover_ack(b, v))

    def _recover_ack(self, b, value):
        r = self.state.get("restoring")
        if r is None or r.get("tid") or r.get("here"):
            return   # (already coming)
        if not value:
            self.state["restoring"]["error"] = (
                f"Couldn't find your backup on {b['name']}'s PC. Make sure their PC is on "
                "with MC Share running, and check both codes.")
            self.changed()
            return
        ack = json.loads(value)
        if not ack.get("ih"):
            self.state["restoring"]["error"] = f"{b['name']}'s PC doesn't have a full backup of yours."
            self.changed()
            return
        tid = self.engine.add_magnet(ack["ih"], self.own_dir, "restore")
        self.state["restoring"].update(tid=tid, error=None)
        self.changed()

    def restore_progress(self):
        r = self.state.get("restoring")
        if not r:
            return None
        if r.get("error"):
            return r["error"]
        if r.get("tid"):
            s = self.engine.status(r["tid"])
            return f"Getting your worlds back… {int(s.progress * 100) if s else 0}%"
        if r.get("here"):
            return "Unpacking your worlds…"
        return "Looking for your backup…"

    def _restore_done(self, tid):
        self.engine.remove(tid)
        self.state["restoring"].update(tid=None, here=0)
        self._put_back()

    def _put_back(self):
        """Unpacks the worlds that came back. The files may still be on their way to the disk (Windows takes
        its time there), so what doesn't open yet is tried again (tick) before it's given up."""
        r = self.state["restoring"]
        r["here"] += 1
        r["last_try"] = time.time()
        problems, put_back = [], r.setdefault("done", {})
        try:
            names = sorted(n for n in os.listdir(self.backup_dir) if n.startswith("index-"))
            data = W.read_encrypted_json(os.path.join(self.backup_dir, names[-1]), self.identity.backup_key)
            with self.lock:
                self.state["index"] = data["worlds"]
        except Exception as e:  # noqa: BLE001 - tried again
            problems.append(e)
        self.last_scan = time.time()  # unpack first, so the next backup has them all
        for e in [] if problems else self.backed_up_worlds():
            if e["id"] not in put_back:
                try:
                    put_back[e["id"]] = self.restore_world(e["id"])
                except Exception as x:  # noqa: BLE001 - the rest still come back
                    problems.append(x)
        if problems and r["here"] < 10:
            r["problem"] = repr(problems[0])
            return
        self.state.pop("restoring", None)
        self.state["own"] = {}
        self.last_scan = 0
        put_back = list(put_back.values())
        self.notices.append(("Your worlds are back",
                             f"{len(put_back)} worlds were put back. They're listed in Backup buddies."))
        self.state["last_restore"] = put_back
        self.changed()


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _size(n):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1000
