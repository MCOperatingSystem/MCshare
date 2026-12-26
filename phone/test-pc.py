"""A PC at home with MC Share, for the test: shares a file, and downloads what the phone shares.
   python3 test-pc.py FOLDER PHONE_SEES_ME_AT (127.0.0.1 or 10.0.2.2)"""
import base64, glob, hashlib, json, os, socket, subprocess, sys, time
to, me = sys.argv[1:3]
desk = subprocess.Popen(json.loads(os.environ["MCSHARE_DESK"]), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def engine(name, *args):
    desk.stdin.write(" ".join([name] + [base64.b64encode(str(a).encode()).decode() for a in args]) + "\n")
    desk.stdin.flush()
    said = base64.b64decode(desk.stdout.readline()).decode()
    assert said[0] == "+", said
    return said[1:]


for d in ("Holiday pictures", "keep", "got"):
    os.makedirs(os.path.join(to, d), exist_ok=True)
for n in ("Beach.png", "Mountains.png"):
    with open(os.path.join(to, "Holiday pictures", n), "wb") as f:
        f.write(os.urandom(9_000_000))
engine("start", os.path.join(to, "keep"), "46881", "MC Share test")
port = int(engine("port"))
engine("make", os.path.join(to, "Holiday pictures"), os.path.join(to, "a.torrent"), "")
engine("add", os.path.join(to, "a.torrent"), to, "share")
mine = json.loads(engine("list"))[0]
print(engine("magnet", mine["id"]) + f"&x.pe={me}:{port}", flush=True)
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(1)
seen = got = tried = None
ways = set()


def say(m):
    """To the phone, and what it answers. An emulated phone also gets it from inside: what comes over the emulator's own
    network doesn't arrive every time (it goes to one of the phone's two addresses)."""
    data = json.dumps({"mcshare": 1, "id": "test-pc", **m}).encode()
    s.sendto(data, ("127.0.0.1", 47870))
    if me == "127.0.0.1":
        return []
    try:
        r = subprocess.run(["adb", "shell", "-T", "toybox nc -u -w 1 127.0.0.1 47870"], input=data, capture_output=True, timeout=3)   # (nc on Android 11 doesn't stop by itself)
    except subprocess.TimeoutExpired as e:
        r = e
    return heard(r.stdout or b"", "from inside")


def heard(data, way):
    try:
        m = json.loads(data)
    except ValueError:
        return []
    if way not in ways:
        ways.add(way)
        print("The phone answers", way, file=sys.stderr, flush=True)
    return [m]


while True:
    said = [] if seen else say({"t": "list", "pc": "Sam on gaming-pc", "port": port, "part": 0, "parts": 1, "items": [{"n": mine["name"], "s": mine["size"], "f": 2, "1": mine["v1"], "2": mine["v2"]}]})
    said += [] if seen else say({"t": "ask"})
    end = time.time() + (0 if seen else 2)
    while said or time.time() < end:
        try:
            m = said.pop() if said else (heard(s.recv(65536), "over the network") or [{}])[0]
        except OSError:
            continue
        for i in m.get("items", []):
            if i["1"] != mine["id"] and not seen:
                seen, phone, tried = i, m["port"], time.time()
                # (the way to an emulated phone, adb forward, is TCP only)
                engine("plain", "1")
                engine("add", f"magnet:?xt=urn:btih:{i['1']}&x.pe=127.0.0.1:{m['port']}", os.path.join(to, "got"), "")
    if seen and not got and time.time() - tried > 15:
        # like the app itself: new connections when nothing comes
        tried = time.time()
        print("Nothing yet:", engine("peers", seen["1"]), file=sys.stderr, flush=True)
        engine("again", seen["1"])
        engine("connect", seen["1"], "127.0.0.1", phone)
    time.sleep(0.5)
    for t in json.loads(engine("list")):
        if seen and not got and t["id"] == seen["1"] and t["finished"]:
            got = glob.glob(os.path.join(to, "got", "*"))[0]
            print("GOT", os.path.basename(got), hashlib.sha256(open(got, "rb").read()).hexdigest(), flush=True)
