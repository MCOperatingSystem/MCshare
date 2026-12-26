// SPDX-License-Identifier: GPL-2.0-or-later
package org.mcos.share;

import java.io.File;
import java.io.IOException;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.file.Files;
import java.util.Collections;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.libtorrent4j.*;
import org.libtorrent4j.alerts.*;
import org.libtorrent4j.swig.*;

/** Torrents (libtorrent, through libtorrent4j), told what to do by phone_app.py. Words in, words out. */
public final class Engine {
    private Engine() { }

    private static final SessionManager session = new SessionManager();
    private static final Map<String, TorrentHandle> all = new ConcurrentHashMap<>();
    private static final Map<String, String> wrong = new ConcurrentHashMap<>();
    private static volatile File keep;

    /** keepIn: where each torrent's place is remembered (ID.resume), for the next start. */
    public static void start(String keepIn, String port, String agent) {
        keep = new File(keepIn);
        keep.mkdirs();
        SettingsPack s = new SettingsPack();
        s.setString(settings_pack.string_types.user_agent.swigValue(), agent);
        s.setString(settings_pack.string_types.listen_interfaces.swigValue(), "0.0.0.0:" + port + ",[::]:" + port);
        for (settings_pack.bool_types on : new settings_pack.bool_types[] {settings_pack.bool_types.enable_dht, settings_pack.bool_types.enable_lsd,
                settings_pack.bool_types.enable_upnp, settings_pack.bool_types.enable_natpmp}) s.setBoolean(on.swigValue(), true);
        // (nothing waits in line)
        s.setInteger(settings_pack.int_types.active_downloads.swigValue(), -1);
        s.setInteger(settings_pack.int_types.active_seeds.swigValue(), -1);
        s.setInteger(settings_pack.int_types.active_limit.swigValue(), 500);
        s.setInteger(settings_pack.int_types.connections_limit.swigValue(), 120);
        // (looking at a link keeps the PCs that have it, so the download starts at once)
        s.setBoolean(settings_pack.bool_types.close_redundant_connections.swigValue(), false);
        s.setInteger(settings_pack.int_types.min_reconnect_time.swigValue(), 5);
        s.setInteger(settings_pack.int_types.max_failcount.swigValue(), 20);
        session.addListener(new AlertListener() {
            @Override public int[] types() { return null; }
            @Override public void alert(Alert<?> a) {
                try { heard(a); } catch (Throwable e) { e.printStackTrace(); }
            }
        });
        session.start(new SessionParams(s));
    }

    private static void heard(Alert<?> a) throws IOException {
        if (a instanceof SaveResumeDataAlert) {
            SaveResumeDataAlert r = (SaveResumeDataAlert) a;
            String id = idOf(r.handle());
            if (!all.containsKey(id)) return;
            File to = new File(keep, id + ".resume"), part = new File(keep, id + ".part");
            Files.write(part.toPath(), AddTorrentParams.writeResumeDataBuf(r.params()));
            part.renameTo(to);
        } else if (a instanceof TorrentFinishedAlert || a instanceof MetadataReceivedAlert) {
            ((TorrentAlert<?>) a).handle().saveResumeData(TorrentHandle.SAVE_INFO_DICT);
        } else if (a instanceof FileErrorAlert || a instanceof TorrentErrorAlert) {
            wrong.put(idOf(((TorrentAlert<?>) a).handle()), a.message());
        }
    }

    private static String idOf(info_hash_t h) { return h.has_v1() ? h.getV1().to_hex() : h.getV2().to_hex(); }
    private static String idOf(TorrentHandle h) { return idOf(h.swig().info_hashes()); }

    /**
     * what: a magnet link, a .torrent file or a .resume file of ours. how: "look" only finds out what it is,
     * "share" is a file of this phone, "" downloads. Returns the torrent's id.
     */
    public static String add(String what, String saveTo, String how) throws IOException {
        AddTorrentParams p;
        if (what.startsWith("magnet:")) p = AddTorrentParams.parseMagnetUri(what);
        else {
            byte[] data = Files.readAllBytes(new File(what).toPath());
            if (what.endsWith(".resume")) {
                error_code e = new error_code();
                add_torrent_params q = libtorrent.read_resume_data_ex(Vectors.bytes2byte_vector(data), e);
                if (e.failed()) throw new IOException(e.message());
                p = new AddTorrentParams(q);
            } else {
                p = new AddTorrentParams();
                p.setTorrentInfo(new TorrentInfo(data));
            }
        }
        if (!saveTo.isEmpty()) p.setSavePath(saveTo);
        torrent_flags_t flags = p.getFlags();
        if (!what.endsWith(".resume")) {
            flags = flags.and_(TorrentFlags.AUTO_MANAGED.inv()).and_(TorrentFlags.PAUSED.inv());
            if (how.equals("look")) flags = flags.or_(TorrentFlags.DEFAULT_DONT_DOWNLOAD);
            if (how.equals("share")) flags = flags.or_(TorrentFlags.SEED_MODE);
        }
        p.setFlags(flags);
        error_code e = new error_code();
        torrent_handle h = session.swig().add_torrent(p.swig(), e);
        if (e.failed()) throw new IOException(e.message());
        TorrentHandle t = new TorrentHandle(h);
        String id = idOf(t);
        all.put(id, t);
        if (!how.equals("look")) t.saveResumeData(TorrentHandle.SAVE_INFO_DICT);
        return id;
    }

    /** Makes torrentFile for a file or folder. */
    public static void make(String path, String torrentFile, String trackers) throws IOException {
        TorrentBuilder b = new TorrentBuilder().path(new File(path)).creator("MC Share");
        for (String t : trackers.split("\n")) if (!t.isEmpty()) b.addTracker(t);
        Files.write(new File(torrentFile).toPath(), b.generate().entry().bencode());
    }

    private static TorrentHandle get(String id) {
        TorrentHandle t = all.get(id);
        if (t == null || !t.isValid()) throw new IllegalArgumentException("no torrent " + id);
        return t;
    }

    /** Downloads what add(..., "look") found. */
    public static void go(String id) {
        TorrentHandle t = get(id);
        TorrentInfo i = t.torrentFile();
        if (i != null) t.prioritizeFiles(Priority.array(Priority.DEFAULT, i.numFiles()));
        t.unsetFlags(TorrentFlags.DEFAULT_DONT_DOWNLOAD);
        t.resume();
        t.saveResumeData(TorrentHandle.SAVE_INFO_DICT);
    }

    public static void pause(String id) { get(id).pause(); get(id).saveResumeData(TorrentHandle.SAVE_INFO_DICT); }

    public static void resume(String id) {
        wrong.remove(id);
        TorrentHandle t = get(id);
        t.swig().clear_error();
        t.resume();
        t.saveResumeData(TorrentHandle.SAVE_INFO_DICT);
    }

    public static void remove(String id, String files) {
        TorrentHandle t = all.remove(id);
        wrong.remove(id);
        new File(keep, id + ".resume").delete();
        if (t == null) return;
        if (files.equals("files")) session.remove(t, SessionHandle.DELETE_FILES); else session.remove(t);
    }

    public static void connect(String id, String ip, String port) {
        get(id).swig().connect_peer(new TcpEndpoint(ip, Integer.parseInt(port)).swig());
    }

    /** The connections of one, for the log: address, kind, libtorrent's flags, bytes that came. */
    public static String peers(String id) {
        StringBuilder b = new StringBuilder();
        for (PeerInfo p : get(id).peerInfo()) b.append(p.ip()).append(' ').append(p.connectionType()).append(" flags ").append(Integer.toHexString(p.flags()))
                .append(" got ").append(p.totalDownload()).append("; ");
        return b.toString();
    }

    /** Drops the connections of one that nothing comes through, and makes new ones. */
    public static void again(String id) { get(id).pause(); get(id).resume(); }

    /** New connections go over plain TCP only ("1"): some networks lose what's sent the other way (uTP). */
    public static void plain(String on) {
        session.applySettings(new SettingsPack().setBoolean(settings_pack.bool_types.enable_outgoing_utp.swigValue(), on.isEmpty()));
    }

    public static String magnet(String id) { return get(id).makeMagnetUri(); }
    public static String port() { return String.valueOf(session.swig().listen_port()); }

    /** Remembers how far everything is. */
    public static void save() { for (TorrentHandle t : all.values()) if (t.isValid() && t.needSaveResumeData()) t.saveResumeData(TorrentHandle.SAVE_INFO_DICT); }

    /** Android changed networks: listen on the new one. */
    public static void network() { session.reopenNetworkSockets(); }

    /** Everything waits ("1") while the phone is on mobile data, or goes on (""). */
    public static void hold(String on) { if (on.isEmpty()) session.resume(); else session.pause(); }

    private static String quote(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 32) b.append(String.format("\\u%04x", (int) c));
            else b.append(c);
        }
        return b.append('"').toString();
    }

    /** Everything, as JSON. */
    public static String list() {
        StringBuilder b = new StringBuilder("[");
        for (Map.Entry<String, TorrentHandle> e : all.entrySet()) {
            TorrentHandle t = e.getValue();
            if (!t.isValid()) continue;
            TorrentStatus s = t.status();
            info_hash_t h = t.swig().info_hashes();
            TorrentInfo i = s.hasMetadata() ? t.torrentFile() : null;
            String bad = wrong.get(e.getKey());
            if (bad == null && s.errorCode().isError()) bad = s.errorCode().getMessage();
            if (b.length() > 1) b.append(',');
            b.append("{\"id\":").append(quote(e.getKey()))
                .append(",\"v1\":").append(quote(h.has_v1() ? h.getV1().to_hex() : ""))
                .append(",\"v2\":").append(quote(h.has_v2() ? h.getV2().to_hex() : ""))
                .append(",\"name\":").append(quote(i != null ? i.name() : t.swig().status(torrent_handle.query_name).getName()))
                .append(",\"size\":").append(i == null ? 0 : size(i.files()))
                .append(",\"files\":").append(i == null ? 0 : count(i.files()))
                .append(",\"done\":").append(s.totalDone())
                .append(",\"down\":").append(s.downloadPayloadRate())
                .append(",\"up\":").append(s.uploadPayloadRate())
                .append(",\"sent\":").append(s.allTimeUpload())
                .append(",\"peers\":").append(s.numPeers())
                .append(",\"known\":").append(i != null)
                .append(",\"finished\":").append(i != null && s.totalDone() >= i.totalSize() || s.isSeeding())
                .append(",\"paused\":").append(!TorrentFlags.PAUSED.and_(s.flags()).eq(new torrent_flags_t()))
                .append(",\"checking\":").append(s.state() == TorrentStatus.State.CHECKING_FILES || s.state() == TorrentStatus.State.CHECKING_RESUME_DATA)
                .append(",\"wrong\":").append(bad == null ? "null" : quote(bad)).append('}');
        }
        return b.append(']').toString();
    }

    // (files made to line up with each other are not the person's)
    private static long size(FileStorage f) {
        long n = 0;
        for (int i = 0; i < f.numFiles(); i++) if (!f.padFileAt(i)) n += f.fileSize(i);
        return n;
    }

    private static int count(FileStorage f) {
        int n = 0;
        for (int i = 0; i < f.numFiles(); i++) if (!f.padFileAt(i)) n++;
        return n;
    }

    /** The files of one, as JSON: [path in its folder, size]. */
    public static String files(String id) {
        TorrentInfo i = get(id).torrentFile();
        StringBuilder b = new StringBuilder("[");
        if (i != null) {
            FileStorage f = i.files();
            for (int k = 0; k < f.numFiles(); k++) {
                if (f.padFileAt(k)) continue;
                if (b.length() > 1) b.append(',');
                b.append('[').append(quote(f.filePath(k))).append(',').append(f.fileSize(k)).append(']');
            }
        }
        return b.append(']').toString();
    }

    /** This phone's home networks: "address broadcast" per line. */
    public static String networks() throws IOException {
        StringBuilder b = new StringBuilder();
        for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces())) {
            if (!n.isUp() || n.isLoopback()) continue;
            for (InterfaceAddress a : n.getInterfaceAddresses())
                if (a.getBroadcast() != null && a.getAddress().isSiteLocalAddress())
                    b.append(a.getAddress().getHostAddress()).append(' ').append(a.getBroadcast().getHostAddress()).append('\n');
        }
        return b.toString();
    }
}
