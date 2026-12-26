import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mcshare import keys, system, worlds as W  # noqa: E402

PRISM = "PrismLauncher/instances" if system.WINDOWS or system.MAC else ".local/share/PrismLauncher/instances"


def make_world(home, inst="Survival", name="My World"):
    d = os.path.join(home, PRISM, inst, "minecraft/saves", name)
    os.makedirs(os.path.join(d, "region"))
    os.makedirs(os.path.join(d, "stats"))
    os.makedirs(os.path.join(d, "datapacks/pack/data"))
    with open(os.path.join(d, "level.dat"), "wb") as f:
        f.write(os.urandom(300))
    with open(os.path.join(d, "region/r.0.0.mca"), "wb") as f:
        f.write(os.urandom(3_000_000))
    with open(os.path.join(d, "stats/abc.json"), "w") as f:
        f.write("{}")
    with open(os.path.join(d, "datapacks/pack/data/x.mcfunction"), "w") as f:
        f.write("say hi")
    with open(os.path.join(d, "passwords.txt"), "w") as f:
        f.write("hunter2")
    with open(os.path.join(d, "region/notes.txt"), "w") as f:
        f.write("secret")
    with open(os.path.join(d, "stats/secret.txt"), "w") as f:
        f.write("secret")
    os.symlink("/etc/passwd", os.path.join(d, "region/r.1.1.mca"))
    return d


class WorldFiles(unittest.TestCase):
    def test_only_world_files(self):
        ok = ["level.dat", "level.dat_old", "icon.png", "region/r.0.0.mca", "DIM-1/region/r.0.0.mca",
              "dimensions/minecraft/x/region/r.0.0.mca", "playerdata/u.dat", "data/raids.dat",
              "stats/u.json", "advancements/u.json", "datapacks/p.zip", "datapacks/p/data/a.mcfunction",
              "generated/minecraft/structures/a.nbt"]
        bad = ["passwords.txt", "notes.json", "region/x.txt", "stats/x.txt", "../level.dat",
               "/etc/passwd", "datapacks/p/data/a.txt", "screenshots/a.png", "region/../../x.dat/../y.txt",
               "a\\b.dat", "logs/latest.log", "session.lock"]
        for p in ok:
            self.assertTrue(W.is_world_file(p), p)
        for p in bad:
            self.assertFalse(W.is_world_file(p), p)

    def test_find_pack_unpack(self):
        with tempfile.TemporaryDirectory() as home:
            d = make_world(home)
            # the Prism mirror of an MCOS launcher instance: same world twice through a link
            os.makedirs(os.path.join(home, system.PLAIN_SAVES[0]))
            os.symlink(os.path.dirname(d), os.path.join(home, *system.PLAIN_SAVES), target_is_directory=True)
            found = W.find_worlds(home)
            self.assertEqual(len(found), 1)
            names = [r for r, _f, _s in found[0].files()]
            self.assertIn("region/r.0.0.mca", names)
            self.assertNotIn("passwords.txt", names)
            self.assertNotIn("region/notes.txt", names)
            self.assertNotIn("region/r.1.1.mca", names)
            ident = keys.Identity.new()
            out = os.path.join(home, "w.mcsb")
            W.pack_world(found[0], out, ident.backup_key)
            with open(out, "rb") as f:
                blob = f.read()
            self.assertNotIn(b"level.dat", blob)
            target = os.path.join(home, "back")
            n = W.unpack_world(out, target, ident.backup_key)
            self.assertEqual(n, len(names))
            with open(os.path.join(d, "region/r.0.0.mca"), "rb") as a, \
                    open(os.path.join(target, "region/r.0.0.mca"), "rb") as b:
                self.assertEqual(a.read(), b.read())
            with self.assertRaises(W.DecryptError):
                W.unpack_world(out, os.path.join(home, "other"), keys.Identity.new().backup_key)

    def test_damaged_file(self):
        with tempfile.TemporaryDirectory() as home:
            ident = keys.Identity.new()
            p = os.path.join(home, "i.mcsb")
            W.write_encrypted_json(p, {"a": 1}, ident.backup_key)
            self.assertEqual(W.read_encrypted_json(p, ident.backup_key), {"a": 1})
            with open(p, "r+b") as f:
                f.seek(-3, 2)
                f.write(b"xyz")
            with self.assertRaises(W.DecryptError):
                W.read_encrypted_json(p, ident.backup_key)

    def test_in_use(self):
        with tempfile.TemporaryDirectory() as home:
            d = make_world(home)
            w = W.World(d, "x")
            lock = os.path.join(d, "session.lock")
            open(lock, "w").close()
            self.assertFalse(w.in_use())
            # another process holds the lock, like Minecraft does
            how = "import msvcrt; msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)" if system.WINDOWS else \
                "import fcntl; fcntl.lockf(fd, fcntl.LOCK_EX)"
            game = subprocess.Popen([sys.executable, "-c", f"import os, sys\nfd = os.open({lock!r}, os.O_RDWR)\n{how}\n"
                                     "print('locked', flush=True)\nsys.stdin.read()"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            game.stdout.readline()
            self.assertTrue(w.in_use())
            game.communicate()
            self.assertFalse(w.in_use())


class Codes(unittest.TestCase):
    def test_codes(self):
        ident = keys.Identity.new()
        self.assertEqual(keys.decode_code(ident.buddy_code), ident.public)
        self.assertEqual(keys.decode_code(ident.recovery_code.lower().replace("-", " ")), ident.seed)
        bad = list(ident.buddy_code)
        bad[3] = "A" if bad[3] != "A" else "B"
        with self.assertRaises(keys.BadCode):
            keys.decode_code("".join(bad))
        self.assertEqual(keys.Identity(ident.seed).public, ident.public)


if __name__ == "__main__":
    unittest.main()
