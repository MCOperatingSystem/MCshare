# SPDX-License-Identifier: GPL-2.0-or-later
"""The phone app's side of MC Share. Engine.java moves the torrents; this decides what happens
to them and talks to MC Share on the PCs at home (the same messages as src/gui/mcsharelan.cpp)."""

import base64
import json
import mimetypes
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid

import phone

KEEP = os.path.join(phone.files, "torrents")
STATE = os.path.join(phone.files, "share.json")
OWN = os.path.join(phone.files, "shared")            # copies of the files shared from this phone
MADE = os.path.join(phone.cache, "made.torrent")
TRACKERS = ["udp://tracker.opentrackr.org:1337/announce", "udp://open.demonii.com:1337/announce", "udp://open.stealth.si:80/announce",
            "udp://exodus.desync.com:6969/announce", "udp://tracker.torrent.eu.org:451/announce"]
_lock = threading.RLock()
_things = {}            # id: {"kind": "download" or "mine", "home": shown to the PCs at home, "at": added, "to": folder}
_settings = {"name": "", "home": True, "wifi": True, "port": 0}
_looking = {}           # what a link turned out to be, before "Download": id: folder
_from = {}              # the PCs named in that link: id: [(ip, port)]
_still = {}             # downloads that nothing comes for: id: {done, since, wait}
_plain = 0              # since when new connections are plain TCP only
_on = _held = False
_now = []               # the engine's list, a moment ago
_told = None


class _Desk:
    """The engine on a computer, for trying the app there: MCSHARE_DESK is the command."""

    def __init__(self, command):
        self.run, self.lock = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True), threading.Lock()

    def __getattr__(self, name):
        def call(*args):
            with self.lock:
                self.run.stdin.write(" ".join([name] + [base64.b64encode(str(a).encode()).decode() for a in args]) + "\n")
                self.run.stdin.flush()
                said = base64.b64decode(self.run.stdout.readline()).decode()
            if said[0] == "-":
                raise OSError(said[1:])
            return said[1:]
        return call


if phone.android():
    from java import jclass
    engine = jclass("org.mcos.share.Engine")
    SDK = jclass("android.os.Build$VERSION").SDK_INT
    ROOT = os.path.join(str(jclass("android.os.Environment").getExternalStoragePublicDirectory("Download").getPath()), "MC Share")
else:
    engine, SDK = _Desk(json.loads(os.environ["MCSHARE_DESK"])), 35
    ROOT = os.path.join(phone.files, "Download", "MC Share")


# ---- starting -------------------------------------------------------------------------------

def _load():
    try:
        with open(STATE) as f:
            got = json.load(f)
        _settings.update(got["settings"])
        _things.update(got["things"])
    except (OSError, ValueError, KeyError):
        pass


def _save():
    with _lock, open(STATE + ".new", "w") as f:
        json.dump({"settings": _settings, "things": _things}, f)
    os.replace(STATE + ".new", STATE)


def _phone_name():
    if not phone.android():
        return "My phone"
    name = jclass("android.provider.Settings$Global").getString(phone.android().getContentResolver(), "device_name")
    return str(name or jclass("android.os.Build").MODEL)


def start():
    """Everything the screens need. ask: Android 10 wants a yes before files go into Download."""
    global _on
    with _lock:
        if not _on:
            _load()
            os.makedirs(KEEP, exist_ok=True)
            os.makedirs(OWN, exist_ok=True)
            _settings["name"] = _settings["name"] or _phone_name()
            _settings["port"] = _settings["port"] or random.randint(20000, 60000)
            engine.start(KEEP, str(_settings["port"]), "MC Share/" + phone.version)
            for id in list(_things):  # noqa: A001
                try:
                    engine.add(os.path.join(KEEP, id + ".resume"), "", "")
                except Exception as e:  # noqa: BLE001 (Java's too)
                    print("Lost", id, e, file=sys.stderr)
                    del _things[id]
            _on = True
            _save()
            threading.Thread(target=_watch, daemon=True).start()
            threading.Thread(target=_home.run, daemon=True).start()
    return {"items": _items(), "home": _home.items(), "settings": _settings, "ask": SDK < 30}


def _metered():
    if not phone.android():
        return False
    net = phone.android().getSystemService("connectivity")
    return net.getActiveNetwork() is not None and bool(net.isActiveNetworkMetered())


def _items():
    out = []
    with _lock:
        for t in _now:
            mine = _things.get(t["id"])
            if mine:
                out.append({**t, "kind": mine["kind"], "home": mine["home"], "at": mine["at"], "held": _held})
    return sorted(out, key=lambda t: -t["at"])


def _watch():
    """Once a second: looks at everything, tells the screens, stops what's done."""
    global _now, _told, _held
    turn, busy = 0, None
    while True:
        try:
            now = json.loads(str(engine.list()))
            for t in now:
                mine = _things.get(t["id"])
                if not mine:
                    continue
                if t["finished"] and mine["kind"] == "download" and not mine.get("done"):
                    mine["done"] = True
                    _save()
                    _scan(t["id"])
                    if not mine["home"] and not mine.get("on"):
                        engine.pause(t["id"])       # (a phone doesn't share by itself: battery and data)
                if t["wrong"] and "ermission" in t["wrong"]:
                    t["wrong"] = "Android won't let MC Share open this file any more."
                elif t["wrong"] and "space" in t["wrong"].lower():
                    t["wrong"] = "The phone is full."
                elif t["wrong"]:
                    t["wrong"] = "The files were moved, changed or deleted."
            _now = now
            if turn % 5 == 0:
                hold = _settings["wifi"] and _metered()
                if hold != _held:
                    _held = hold
                    engine.hold("1" if hold else "")
                for t in [] if hold else now:
                    if not t["finished"] and not t["paused"] and not t["wrong"] and not t["peers"]:
                        _meet(t["id"])
            _unstick(now)
            if turn % 30 == 29:
                engine.save()
            items = _items()
            said = json.dumps(items)
            if said != _told:
                _told = said
                phone.emit("items", items)
            going = [t for t in items if not t["finished"] and not t["paused"] and not t["wrong"]]
            shared = [t for t in items if t["finished"] and not t["paused"] and not t["wrong"]]
            text, part = None, None
            if _held:
                pass
            elif going:
                size = sum(t["size"] for t in going)
                part = sum(t["done"] for t in going) / size if size else None
                text = going[0]["name"] if len(going) == 1 else f"{len(going)} downloads"
            elif shared:
                text = f"Sharing {shared[0]['name'] if len(shared) == 1 else f'{len(shared)} things'}"
            if (text, part) != busy:
                busy = text, part
                phone.busy(text, part)
        except Exception:  # noqa: BLE001 (it goes on with the next second)
            import traceback
            traceback.print_exc()
        turn += 1
        time.sleep(1)


def _unstick(now):
    """A download that's connected while nothing comes gets new connections: after 15 seconds (8 for the details), then ever less often.
    So does a link whose details don't come, when it says who has it."""
    global _plain
    for t in now:
        s = _still.get(t["id"])
        way = t["peers"] or not t["known"] and _from.get(t["id"])
        if _held or t["finished"] or t["paused"] or t["wrong"] or not way or t["known"] and t["id"] in _looking:
            _still.pop(t["id"], None)
        elif not s or t["done"] > s["done"] or t["down"] > 1000:
            _still[t["id"]] = {"done": t["done"], "since": time.time(), "wait": 15 if t["known"] else 8}
        elif time.time() - s["since"] > s["wait"]:
            print("Nothing comes for", t["name"], engine.peers(t["id"]), file=sys.stderr)
            s.update(since=time.time(), wait=s["wait"] * 3)
            _plain = time.time()
            engine.plain("1")
            engine.again(t["id"])
            _meet(t["id"])
    if _plain and time.time() - _plain > 60:
        _plain = 0
        engine.plain("")


def _meet(id):  # noqa: A002
    """Asks the PCs known to have it again: the connection breaks when a phone sleeps or changes networks."""
    for ip, port in _from.get(id) or _things.get(id, {}).get("from", []):
        engine.connect(id, ip, str(port))


def _scan(id):  # noqa: A002
    """Shows finished files to Gallery, Files and music apps."""
    if phone.android():
        paths = [f["path"] for f in files(id)]
        jclass("android.media.MediaScannerConnection").scanFile(phone.android(), paths, None, None)


# ---- downloads --------------------------------------------------------------------------------

MAGNET = re.compile(r"magnet:\?\S+", re.I)


def look(text="", path=""):
    """Finds out what a link or a .torrent file is. The answer comes with the next "looked"."""
    if path:
        if os.path.getsize(path) > 50_000_000:
            raise phone.Problem("That's not a torrent file.")
        what = path
    else:
        found = MAGNET.search(text)
        if not found and not re.fullmatch(r"\s*([0-9a-fA-F]{40}|[0-9a-fA-F]{64})\s*", text):
            raise phone.Problem("That isn't an MC Share link. It starts with magnet:?" if text.strip() else "Paste a link first.")
        what = found.group() if found else _magnet(text.strip().lower())
        if "btih:" not in what and "btmh:" not in what:
            raise phone.Problem("Part of that link is missing. Copy all of it.")
    os.makedirs(ROOT, exist_ok=True)
    try:
        id = str(engine.add(what, ROOT, "look"))  # noqa: A001
    except Exception as e:  # noqa: BLE001
        print(e, file=sys.stderr)
        raise phone.Problem("That torrent file is damaged." if path else "That link doesn't work. Copy it again.") from e
    if id in _things:
        return {"id": id, "have": True}
    _looking[id] = time.time()
    _from[id] = [] if path else [(ip, int(port)) for ip, port in re.findall(r"[?&]x\.pe=(\d+(?:\.\d+){3}):(\d{1,5})(?=&|$)", urllib.parse.unquote(what))]
    _home.want()
    end = time.time() + 1.5         # (often it's there at once)
    while time.time() < end and not (got := _look(id))["known"]:
        time.sleep(.1)
    return got


def _magnet(hash):  # noqa: A002
    return f"magnet:?xt=urn:{'btih:' if len(hash) == 40 else 'btmh:1220'}{hash}" + "".join("&tr=" + urllib.parse.quote(t, "") for t in TRACKERS)


def _look(id):  # noqa: A002
    t = next(t for t in json.loads(str(engine.list())) if t["id"] == id)
    free = shutil.disk_usage(ROOT).free
    return {"id": id, "name": t["name"], "size": t["size"], "files": t["files"], "known": t["known"], "peers": t["peers"],
            "fits": t["size"] + 200_000_000 < free, "free": free}


def looked(id):  # noqa: A002
    return _look(id) if id in _looking else None


def download(id):  # noqa: A002
    _looking.pop(id)
    _things[id] = {"kind": "download", "home": False, "at": time.time(), "from": _from.pop(id, [])}
    _save()
    engine.go(id)


def forget(id):  # noqa: A002
    """The person closed the question."""
    _from.pop(id, None)
    if _looking.pop(id, None):
        engine.remove(id, "files")


def pause(id):  # noqa: A002
    _things[id]["on"] = False
    engine.pause(id)
    _save()


def resume(id):  # noqa: A002
    _things[id]["on"] = True
    engine.resume(id)
    _save()


def remove(id, too):  # noqa: A002
    """too: the files as well. (The copies of what this phone shares always go.)"""
    mine = _things.pop(id)
    _save()
    engine.remove(id, "files" if too or mine["kind"] == "mine" else "")
    if mine["kind"] == "mine":
        shutil.rmtree(mine["to"], ignore_errors=True)
    _home.changed()


def files(id):  # noqa: A002
    root = _things[id].get("to", ROOT)
    return [{"name": p.split("/", 1)[-1], "path": os.path.join(root, p), "size": s, "mime": mimetypes.guess_type(p)[0] or "application/octet-stream"}
            for p, s in json.loads(str(engine.files(id)))]


def link(id):  # noqa: A002
    return str(engine.magnet(id))


# ---- sharing ------------------------------------------------------------------------------------

def share(paths, name, home):
    """Shares picked files. They're copies inside the app, so they stay when the originals go."""
    to = os.path.join(OWN, uuid.uuid4().hex)
    os.makedirs(to)
    try:
        phone.busy("Getting it ready")
        what = os.path.join(to, _clean(name) if len(paths) > 1 else os.path.basename(paths[0]))
        if len(paths) > 1:
            os.makedirs(what)
            for p in paths:
                stem, end = os.path.splitext(os.path.basename(p))
                at, n = os.path.join(what, stem + end), 2
                while os.path.exists(at):
                    at, n = os.path.join(what, f"{stem} ({n}){end}"), n + 1
                shutil.move(p, at)
        else:
            shutil.move(paths[0], what)
        engine.make(what, MADE, "\n".join(TRACKERS))
        id = str(engine.add(MADE, to, "share"))  # noqa: A001
    except Exception:
        shutil.rmtree(to, ignore_errors=True)
        raise
    finally:
        phone.busy(None)
    if id in _things:           # (shared before: the older copy does)
        if _things[id].get("to") != to:
            shutil.rmtree(to, ignore_errors=True)
    else:
        _things[id] = {"kind": "mine", "home": home, "at": time.time(), "to": to, "done": True}
    _save()
    _home.changed()
    return {"id": id, "link": link(id)}


def _clean(name):
    return re.sub(r'[\x00-\x1f/\\:*?"<>|]', "", name).strip(". ")[:120] or "Files from my phone"


def show(id, home):  # noqa: A002
    """Shows a finished thing to the PCs at home, or stops showing it."""
    mine = _things[id]
    mine["home"] = home
    if home:
        engine.resume(id)
    elif mine["kind"] == "download" and not mine.get("on"):
        engine.pause(id)
    _save()
    _home.changed()


def settings(**new):
    _settings.update({k: v for k, v in new.items() if k in _settings})
    _settings["name"] = _settings["name"].strip()[:60] or _phone_name()
    _save()
    _home.changed()
    return _settings


# ---- the PCs at home ----------------------------------------------------------------------------

PORT, V1, V2 = 47870, re.compile("[0-9a-f]{40}"), re.compile("[0-9a-f]{64}")


def _local(ip):
    a = [int(n) for n in ip.split(".")]
    return a[0] in (10, 127) or a[:2] in ([192, 168], [169, 254]) or (a[0] == 172 and 16 <= a[1] < 32)


class _Home:
    def __init__(self):
        self.id, self.pcs, self.met, self.lock = str(uuid.uuid4()), {}, {}, threading.RLock()
        self.wake, self.send, self.told = threading.Event(), None, None

    def changed(self):
        self.wake.set()

    def items(self):
        have = {h for t in _now if t["id"] in _things for h in (t["v1"], t["v2"]) if h}
        with self.lock:
            out = [{**{k: i[k] for k in ("n", "s", "f", "pc", "key")}, "have": bool({i["1"], i["2"]} & have)} for p in self.pcs.values() for i in p.values()]
        return sorted(out, key=lambda i: (i["n"].lower(), i["pc"]))

    def run(self):
        self.send = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.send.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.send.bind(("0.0.0.0", 0))
        hear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        hear.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            hear.bind(("0.0.0.0", PORT))
            threading.Thread(target=self.listen, args=(hear,), daemon=True).start()
        except OSError as e:
            print("Can't hear the home network:", e, file=sys.stderr)
        threading.Thread(target=self.listen, args=(self.send,), daemon=True).start()
        if phone.android():
            # (without it many phones don't pass on what's sent to everyone)
            lock = phone.android().getSystemService("wifi").createMulticastLock("mcshare")
            lock.setReferenceCounted(False)
            lock.acquire()
        self.all({"t": "ask"})
        turn, last = 0, None
        while True:
            try:
                mine = self.mine()
                if mine != last or turn % 5 == 0:
                    last = mine
                    for m in mine:
                        self.all(m)
                if turn % 3 == 0:
                    self.want()
                self.expire()
                self.tell()
            except Exception as e:  # noqa: BLE001
                print("Home network:", repr(e), file=sys.stderr)
            self.wake.wait(5)
            self.wake.clear()
            turn += 1

    def tell(self):
        items = self.items()
        if items != self.told:
            self.told = items
            phone.emit("home", items)

    def pack(self, m):
        return json.dumps({"mcshare": 1, "id": self.id, **m}, ensure_ascii=False, separators=(",", ":")).encode()

    def all(self, m):
        """To every PC on this phone's Wi-Fi."""
        for line in str(engine.networks()).splitlines():
            try:
                self.send.sendto(self.pack(m), (line.split()[1], PORT))
            except OSError:
                pass

    def mine(self):
        """What this phone shows, as messages small enough for any network."""
        parts, used = [[]], 0
        for t in _now if _settings["home"] and not _held else []:
            if not _things.get(t["id"], {}).get("home") or not t["finished"] or t["paused"] or t["wrong"]:
                continue
            i = {"n": t["name"], "s": t["size"], "f": t["files"], **({"1": t["v1"]} if t["v1"] else {}), **({"2": t["v2"]} if t["v2"] else {})}
            n = len(json.dumps(i, ensure_ascii=False).encode()) + 1
            if used + n > 6700:
                parts.append([])
                used = 0
            parts[-1].append(i)
            used += n
        return [{"t": "list", "pc": _settings["name"], "port": int(str(engine.port())), "part": n, "parts": len(parts), "items": p} for n, p in enumerate(parts)]

    def want(self):
        hashes = [t["v1"] or t["v2"] for t in json.loads(str(engine.list())) if not t["finished"] and not t["paused"]][:64]
        if hashes and self.send:
            self.all({"t": "want", "h": hashes})

    def expire(self):
        now = time.time()
        with self.lock:
            for id, items in list(self.pcs.items()):  # noqa: A001
                self.pcs[id] = {k: i for k, i in items.items() if now - i["seen"] < 80}
                if not self.pcs[id]:
                    del self.pcs[id]
            self.met = {k: t for k, t in self.met.items() if now - t < 60}

    def listen(self, s):
        while True:
            try:
                data, at = s.recvfrom(65536)
                if _local(at[0]):
                    self.heard(json.loads(data), at, s)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                print("Home network:", repr(e), file=sys.stderr)
                time.sleep(.05)

    def heard(self, m, at, s):
        id, kind, port = m.get("id"), m.get("t"), m.get("port", 0)  # noqa: A001
        if m.get("mcshare") != 1 or not isinstance(id, str) or not id or id == self.id or len(id) > 64:
            return
        good = isinstance(port, int) and 0 < port < 65536
        if kind == "ask":
            for p in self.mine():
                s.sendto(self.pack(p), at)
        elif kind == "bye":
            with self.lock:
                self.pcs.pop(id, None)
            self.tell()
        elif kind == "want":
            hashes = [h for h in m["h"][:64] if isinstance(h, str)]
            ours = {h for t in _now if t["id"] in _things and t["known"] and not t["paused"] and t["done"] for h in (t["v1"], t["v2"]) if h}
            have = [h for h in hashes if h in ours]
            if have and not _held:
                s.sendto(self.pack({"t": "have", "port": int(str(engine.port())), "h": have}), at)
        elif kind == "have" and good:
            for h in m["h"][:64]:
                t = next((t for t in json.loads(str(engine.list())) if h and h in (t["v1"], t["v2"]) and not t["finished"] and not t["paused"]), None)
                if t and (t["id"], at[0], port) not in self.met:
                    self.met[t["id"], at[0], port] = time.time()
                    engine.connect(t["id"], at[0], str(port))
        elif kind == "list" and good:
            pc, new = " ".join(str(m.get("pc", "")).split())[:200] or at[0], {}
            for i in m["items"]:
                name, size, count, v1, v2 = " ".join(str(i.get("n", "")).split())[:200], i.get("s"), i.get("f"), i.get("1", ""), i.get("2", "")
                if (v1 and not V1.fullmatch(v1)) or (v2 and not V2.fullmatch(v2)) or not (v1 or v2) or not name \
                        or not isinstance(size, int) or not isinstance(count, int) or not 0 <= size < 1e15 or not 0 < count <= 1e7:
                    continue
                new[v1 or v2] = {"n": name, "s": size, "f": count, "1": v1, "2": v2, "pc": pc, "ip": at[0], "port": port, "seen": time.time(), "key": id + "/" + (v1 or v2)}
            with self.lock:
                if id not in self.pcs and len(self.pcs) >= 64:
                    return
                if m.get("parts") == 1:
                    self.pcs[id] = {}
                self.pcs.setdefault(id, {}).update(list(new.items())[:500])
                if not self.pcs[id]:
                    del self.pcs[id]
            self.tell()


_home = _Home()


def around():
    """Asks the PCs at home again."""
    _home.all({"t": "ask"})
    _home.changed()


def take(key):
    """Downloads something a PC at home shows."""
    id, _, what = key.partition("/")  # noqa: A001
    with _home.lock:
        i = _home.pcs.get(id, {}).get(what)
    if not i:
        raise phone.Problem("That PC isn't there any more. Is MC Share still open on it?")
    parts = [*(["xt=urn:btih:" + i["1"]] if i["1"] else []), *(["xt=urn:btmh:1220" + i["2"]] if i["2"] else []),
             "dn=" + urllib.parse.quote(i["n"], ""), f"x.pe={i['ip']}:{i['port']}"]
    return look("magnet:?" + "&".join(parts))
