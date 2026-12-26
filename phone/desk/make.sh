#!/bin/sh
# Makes the engine for this computer (Java and libtorrent4j) and prints the command that runs it.
set -e
here=$(cd "$(dirname "$0")" && pwd) to=${TMPDIR:-/tmp}/mcshare-desk v=2.1.0-39
mkdir -p "$to"
for a in libtorrent4j libtorrent4j-linux; do
  [ -s "$to/$a.jar" ] || curl -fsSL --retry 8 --retry-all-errors --retry-delay 5 -A "Gradle/8.14.3" -o "$to/$a.jar" "https://repo1.maven.org/maven2/org/libtorrent4j/$a/$v/$a-$v.jar"
done
(cd "$to" && unzip -qo libtorrent4j-linux.jar 'lib/x86_64/*')
javac -nowarn -d "$to" -cp "$to/libtorrent4j.jar" "$here/../java/org/mcos/share/Engine.java" "$here/Desk.java" 2>/dev/null
echo "[\"java\", \"-Dlibtorrent4j.jni.path=$to/lib/x86_64/libtorrent4j.so\", \"-cp\", \"$to:$to/libtorrent4j.jar\", \"Desk\"]"
