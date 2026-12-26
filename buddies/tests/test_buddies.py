"""Two PCs as backup buddies, plus a new PC getting the worlds back, all on 127.0.0.1
with a small DHT of their own."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mcshare import buddies as B  # noqa: E402
from mcshare.engine import Engine  # noqa: E402
from test_worlds import make_world  # noqa: E402

LOCAL = {"dht_restrict_routing_ips": False, "dht_restrict_search_ips": False,
         "dht_enforce_node_id": False, "dht_prefer_verified_node_ids": False,
         "dht_bootstrap_nodes": "", "enable_upnp": False, "enable_natpmp": False,
         "enable_lsd": False, "dht_ignore_dark_internet": False,
         "allow_multiple_connections_per_ip": True, "dht_block_ratelimit": 100000}
PORT = 7301


class BackupBuddies(unittest.TestCase):
    def setUp(self):
        B.SETTLE = 0
        self.tmp = tempfile.TemporaryDirectory()
        r = self.tmp.name
        self.engines = [Engine(os.path.join(r, n), PORT + i, dict(LOCAL, listen_interfaces=f"127.0.0.1:{PORT + i}"))
                        for i, n in enumerate("abcd")]
        for e in self.engines:
            for j in range(4):
                e.session.add_dht_node(("127.0.0.1", PORT + j))
        make_world(os.path.join(r, "ahome"), name="Alpha")
        make_world(os.path.join(r, "bhome"), name="Beta")
        self.a = B.Buddies(self.engines[0], os.path.join(r, "a"), os.path.join(r, "ahome"))
        self.b = B.Buddies(self.engines[1], os.path.join(r, "b"), os.path.join(r, "bhome"))
        self.all = [self.a, self.b]

    def tearDown(self):
        del self.engines
        self.tmp.cleanup()

    def spin(self, until, seconds=120):
        end = time.time() + seconds
        n = 0
        while time.time() < end:
            for e in self.engines:
                e.pump()
            for x in self.all:
                x.tick()
            n += 1
            if n % 20 == 0:   # loopback peers: no trackers here, so introduce them
                for i, e in enumerate(self.engines):
                    for h in e.handles.values():
                        for j in range(4):
                            if j != i:
                                h.connect_peer(("127.0.0.1", PORT + j))
            if n % 60 == 0:
                for x in self.all:
                    x.check_now()
            if until():
                return True
            time.sleep(0.1)
        return False

    def test_backup_and_recover(self):
        a, b = self.a, self.b
        self.assertTrue(self.spin(lambda: False, 3) is False)
        a.add_buddy("Bee", b.identity.buddy_code)
        b.add_buddy("Ay", a.identity.buddy_code)
        ab = a.buddy(b.identity.public.hex())
        ba = b.buddy(a.identity.public.hex())
        ok = self.spin(lambda: a.my_status(ab).startswith("All your") and b.my_status(ba).startswith("All your"))
        self.assertTrue(ok, (a.my_status(ab), b.my_status(ba)))
        held = os.path.join(b.buddies_dir, a.identity.public.hex(), B.TORRENT_NAME)
        files = os.listdir(held)
        self.assertEqual(len(files), 2)
        for n in files:  # only encrypted files at the buddy's
            with open(os.path.join(held, n), "rb") as f:
                self.assertTrue(f.read(5) == b"MCSB\x01")

        # a new PC with A's recovery code gets the worlds back from B
        c = B.Buddies(self.engines[2], os.path.join(self.tmp.name, "c"), os.path.join(self.tmp.name, "chome"))
        self.all.append(c)
        c.last_scan = time.time()
        c.recover(a.identity.recovery_code, "Bee", b.identity.buddy_code)
        ok = self.spin(lambda: c.state.get("last_restore"))
        self.assertTrue(ok, (c.restore_progress(), c.state.get("restoring"), c.notices, c.state.get("last_restore")))
        back = c.state["last_restore"][0]
        self.assertTrue(os.path.isfile(os.path.join(back, "level.dat")))
        self.assertFalse(os.path.exists(os.path.join(back, "passwords.txt")))


if __name__ == "__main__":
    unittest.main()
