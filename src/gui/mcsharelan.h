/*
 * MC Share, a qBittorrent fork for MC OS
 * Copyright (C) 2026  MC OS contributors
 *
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of the GNU General Public License
 * as published by the Free Software Foundation; either version 2
 * of the License, or (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
 *
 * In addition, as a special exception, the copyright holders give permission to
 * link this program with the OpenSSL project's "OpenSSL" library (or with
 * modified versions of it that use the same license as the "OpenSSL" library),
 * and distribute the linked executables. You must obey the GNU General Public
 * License in all respects for all of the code used other than "OpenSSL".  If you
 * modify file(s), you may extend this exception to your version of the file(s),
 * but you are not obligated to do so. If you do not wish to do so, delete this
 * exception statement from your version.
 */

// MC Share on a home network.
//
// PCs running MC Share on the same network find each other with small UDP broadcasts on
// port 47870 (a port above 1024, so Fedora's default firewall lets it in, unlike BitTorrent's
// own Local Peer Discovery on 6771). Two things go over it:
//
//  * "On my network": every PC lists what it shares with the "On my network" tag (name,
//    size, info hash). Other PCs show that list and download with one click, straight from
//    that PC: the magnet they build carries the sharer's address, so no internet is needed.
//  * "Who has this?": for every unfinished download, MC Share asks the network every 15 s.
//    A PC that has it answers, and both connect directly. So a link pasted from a chat
//    also downloads at full speed from the PC next door, even with the internet down.
//
// Packets only come from and go to private network addresses, and everything received is
// checked (sizes, hex hashes, name length) before it's shown.

#pragma once

#include <QDateTime>
#include <QHash>
#include <QHostAddress>
#include <QList>
#include <QObject>
#include <QWidget>

class QCheckBox;
class QLabel;
class QTimer;
class QTreeWidget;
class QUdpSocket;

namespace BitTorrent
{
    class Torrent;
}

namespace MCShare
{
    // the tag on shared things that other PCs on the network can see
    QString networkTag();

    // "Let PCs on this network see what I share" (on by default)
    bool isNetworkSharingOn();
    void setNetworkSharingOn(bool on);

    struct NetworkItem
    {
        QString name;
        qint64 size = 0;
        int files = 0;
        QString v1;   // SHA-1 info hash, hex (empty for v2-only)
        QString v2;   // SHA-256 info hash, hex (empty for v1-only)
        QString pc;   // who shares it
        QHostAddress ip;
        quint16 port = 0;
        QDateTime seen;

        QString key() const { return v1.isEmpty() ? v2 : v1; }
        QString magnet() const;
    };

    class LocalNetwork final : public QObject
    {
        Q_OBJECT
        Q_DISABLE_COPY_MOVE(LocalNetwork)

    public:
        static constexpr quint16 PORT = 47870;

        explicit LocalNetwork(QObject *parent = nullptr);
        ~LocalNetwork() override;

        // what other PCs share right now, newest names first
        QList<NetworkItem> items() const;
        bool isListening() const;
        QString pcName() const;

        // asks every PC to send its list now (when the tab is opened)
        void askAround();
        // sends our list now (after a share or a change of the setting)
        void announceNow();

        static BitTorrent::Torrent *findTorrent(const QString &hash);

    signals:
        void itemsChanged();

    private:
        void readSocket(QUdpSocket *socket);
        void handle(const QByteArray &data, const QHostAddress &from, quint16 fromPort);
        void broadcast(const QByteArray &data);
        void sendTo(const QByteArray &data, const QHostAddress &to, quint16 port);
        QList<QByteArray> listPackets() const;
        void sendList(const QHostAddress &to = {}, quint16 port = 0);
        void askForDownloads();
        void tick();
        void expire();

        QUdpSocket *m_listen = nullptr;
        QUdpSocket *m_send = nullptr;
        QTimer *m_timer = nullptr;
        QString m_id;
        QString m_pc;
        int m_ticks = 0;
        QByteArray m_lastListHash;
        // sender id -> its items
        QHash<QString, QHash<QString, NetworkItem>> m_items;
        // "torrent hash|ip:port" -> when we last connected, so answers don't cause a connect storm
        QHash<QString, QDateTime> m_connected;
    };

    class LocalNetworkWidget final : public QWidget
    {
        Q_OBJECT
        Q_DISABLE_COPY_MOVE(LocalNetworkWidget)

    public:
        explicit LocalNetworkWidget(LocalNetwork *network, QWidget *parent = nullptr);

    signals:
        // the main window hands this to the usual "add a link" flow (Download dialog)
        void downloadRequested(const QString &magnet);

    protected:
        void showEvent(QShowEvent *event) override;

    private:
        void refresh();
        void download(const NetworkItem &item);

        LocalNetwork *m_network = nullptr;
        QTreeWidget *m_list = nullptr;
        QLabel *m_empty = nullptr;
        QLabel *m_problem = nullptr;
        QCheckBox *m_showMine = nullptr;
    };
}
