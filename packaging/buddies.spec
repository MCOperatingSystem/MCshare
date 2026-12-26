# -*- mode: python -*-
# PyInstaller: the Backup buddies service with the Python it needs, for the Windows and Mac versions.
import os
import sys

root = os.path.abspath(os.path.join(SPECPATH, ".."))
src = os.path.join(root, "buddies")
a = Analysis([os.path.join(src, "mc-share-buddies")], pathex=[src], excludes=["tkinter"],
             hiddenimports=["mcshare." + m for m in ("buddies", "engine", "keys", "system", "worlds")])
pyz = PYZ(a.pure)
utf8 = [("X utf8_mode=1", None, "OPTION")]
exe = EXE(pyz, a.scripts, utf8, exclude_binaries=True, name="mc-share-buddies", console=False, icon="NONE")
coll = COLLECT(exe, a.binaries, a.datas, name="buddies")
