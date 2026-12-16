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

#include "mcsharelan.h"

#ifdef Q_OS_UNIX
#include <pwd.h>
#include <unistd.h>
#endif

#include <QCheckBox>
#include <QCryptographicHash>
#include <QHeaderView>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QMessageBox>
#include <QNetworkInterface>
#include <QPushButton>
#include <QRegularExpression>
#include <QSysInfo>
#include <QTimer>
#include <QTreeWidget>
#include <QUdpSocket>
#include <QUrl>
#include <QUuid>
#include <QVBoxLayout>

#include "base/bittorrent/infohash.h"
#include "base/bittorrent/peeraddress.h"
#include "base/bittorrent/session.h"
#include "base/bittorrent/torrent.h"
#include "base/global.h"
#include "base/settingsstorage.h"
#include "base/tag.h"
#include "base/utils/misc.h"
#include "uithememanager.h"

namespace
{
    const QString SHOW_KEY = u"MCShare/ShowOnNetwork"_s;
    const int PROTOCOL = 1;
    const int MAX_PACKET = 7000;        // stays well under any network's UDP size limit
    const int MAX_ITEMS_PER_PC = 500;
    const int MAX_PCS = 64;
    const int MAX_HASHES = 64;
    const int TICK_MS = 5000;           // list every 25 s, "who has this?" every 15 s
    const qint64 FORGET_AFTER_S = 80;   // a PC that stops answering disappears from the list
    const qint64 RECONNECT_AFTER_S = 60;

    const QRegularExpression V1_RE {u"^[0-9a-f]{40}$"_s};
    const QRegularExpression V2_RE {u"^[0-9a-f]{64}$"_s};

    // only PCs on the same home/school network, never the internet
    QHostAddress plain(const QHostAddress &address)
    {
        bool isV4 = false;
        const quint32 v4 = address.toIPv4Address(&isV4);
        return isV4 ? QHostAddress(v4) : address;
    }

    bool isLocal(const QHostAddress &address)
    {
        const QHostAddress a = plain(address);
        return a.isLoopback() || a.isLinkLocal() || a.isPrivateUse();
    }

    QString cleanName(QString name)
    {
        name.remove(QRegularExpression(u"[\\x00-\\x1f\\x7f]"_s));
        name = name.trimmed();
        if (name.size() > 200)
            name = name.left(200) + u"…"_s;
        return name;
    }

    QByteArray pack(const QJsonObject &obj)
    {
        QJsonObject full = obj;
        full[u"mcshare"_s] = PROTOCOL;
        return QJsonDocument(full).toJson(QJsonDocument::Compact);
    }

    QJsonArray limited(const QJsonArray &array)
    {
        QJsonArray out;
        for (qsizetype i = 0; (i < array.size()) && (i < MAX_HASHES); ++i)
            out.append(array.at(i));
        return out;
    }

    QString hashOf(const BitTorrent::Torrent *torrent)
    {
        const BitTorrent::InfoHash hash = torrent->infoHash();
        return hash.v1().isValid() ? hash.v1().toString() : hash.v2().toString();
    }
}

QString MCShare::networkTag()
{
    return u"On my network"_s;
}

bool MCShare::isNetworkSharingOn()
{
    return SettingsStorage::instance()->loadValue<bool>(SHOW_KEY, true);
}

void MCShare::setNetworkSharingOn(const bool on)
{
    SettingsStorage::instance()->storeValue(SHOW_KEY, on);
}

QString MCShare::NetworkItem::magnet() const
{
    QStringList parts;
    if (!v1.isEmpty())
        parts << u"xt=urn:btih:"_s + v1;
    if (!v2.isEmpty())
        parts << u"xt=urn:btmh:1220"_s + v2;
    parts << u"dn="_s + QString::fromLatin1(QUrl::toPercentEncoding(name));
    // the sharer's own address: the download starts from that PC right away, no internet needed
    parts << u"x.pe="_s + plain(ip).toString() + u':' + QString::number(port);
    return u"magnet:?"_s + parts.join(u'&');
}

// ---- the network part ---------------------------------------------------------------

MCShare::LocalNetwork::LocalNetwork(QObject *parent)
    : QObject(parent)
    , m_listen {new QUdpSocket(this)}
    , m_send {new QUdpSocket(this)}
    , m_timer {new QTimer(this)}
    , m_id {QUuid::createUuid().toString(QUuid::WithoutBraces)}
{
    QString person;
#ifdef Q_OS_UNIX
    if (const passwd *pw = ::getpwuid(::getuid()))
    {
        person = QString::fromLocal8Bit(pw->pw_gecos).section(u',', 0, 0).trimmed();
        if (person.isEmpty())
            person = QString::fromLocal8Bit(pw->pw_name);
    }
#endif
    if (person.isEmpty())
        person = qEnvironmentVariable("USER", qEnvironmentVariable("USERNAME"));
    const QString host = QSysInfo::machineHostName();
    m_pc = cleanName(person.isEmpty() ? host : (host.isEmpty() ? person : tr("%1 on %2").arg(person, host)));

    // several people can be logged in on one PC, so the port is shared
    m_listen->bind(QHostAddress::AnyIPv4, PORT, (QUdpSocket::ShareAddress | QUdpSocket::ReuseAddressHint));
    m_send->bind(QHostAddress::AnyIPv4, 0);
    connect(m_listen, &QUdpSocket::readyRead, this, [this] { readSocket(m_listen); });
    connect(m_send, &QUdpSocket::readyRead, this, [this] { readSocket(m_send); });

    connect(m_timer, &QTimer::timeout, this, &LocalNetwork::tick);
    m_timer->start(TICK_MS);

    // a new download: ask the network for it straight away (a pasted link from a friend at home)
    connect(BitTorrent::Session::instance(), &BitTorrent::Session::torrentAdded, this, [this]
    {
        QTimer::singleShot(1000, this, &LocalNetwork::askForDownloads);
    });

    QTimer::singleShot(0, this, [this]
    {
        askAround();
        sendList();
        askForDownloads();
    });
}

MCShare::LocalNetwork::~LocalNetwork()
{
    // tell the others to take our things off their lists now, not in 80 seconds
    broadcast(pack({{u"t"_s, u"bye"_s}, {u"id"_s, m_id}}));
}

bool MCShare::LocalNetwork::isListening() const
{
    return m_listen->state() == QAbstractSocket::BoundState;
}

QString MCShare::LocalNetwork::pcName() const
{
    return m_pc;
}

QList<MCShare::NetworkItem> MCShare::LocalNetwork::items() const
{
    QList<NetworkItem> all;
    for (const auto &pcItems : m_items)
    {
        for (const NetworkItem &item : pcItems)
            all.append(item);
    }
    std::ranges::sort(all, [](const NetworkItem &a, const NetworkItem &b)
    {
        const int byName = a.name.localeAwareCompare(b.name);
        return (byName != 0) ? (byName < 0) : (a.pc < b.pc);
    });
    return all;
}

BitTorrent::Torrent *MCShare::LocalNetwork::findTorrent(const QString &hash)
{
    const QString h = hash.toLower();
    for (BitTorrent::Torrent *torrent : BitTorrent::Session::instance()->torrents())
    {
        const BitTorrent::InfoHash info = torrent->infoHash();
        if (((h.size() == 40) && ((info.v1().isValid() && (info.v1().toString() == h)) || (torrent->id().toString() == h)))
                || ((h.size() == 64) && info.v2().isValid() && (info.v2().toString() == h)))
        {
            return torrent;
        }
    }
    return nullptr;
}

void MCShare::LocalNetwork::askAround()
{
    broadcast(pack({{u"t"_s, u"ask"_s}, {u"id"_s, m_id}}));
}

void MCShare::LocalNetwork::announceNow()
{
    m_lastListHash.clear();
    sendList();
}

void MCShare::LocalNetwork::tick()
{
    ++m_ticks;
    // what we show changed (new share, removed, paused, setting): send now; else every 25 s
    QCryptographicHash hash {QCryptographicHash::Sha1};
    for (const QByteArray &packet : listPackets())
        hash.addData(packet);
    const QByteArray listHash = hash.result();
    if ((listHash != m_lastListHash) || ((m_ticks % 5) == 0))
        sendList();
    if ((m_ticks % 3) == 0)
        askForDownloads();
    expire();
}

QList<QByteArray> MCShare::LocalNetwork::listPackets() const
{
    QList<QJsonArray> chunks {QJsonArray()};
    int chunkBytes = 0;
    if (isNetworkSharingOn())
    {
        for (const BitTorrent::Torrent *torrent : BitTorrent::Session::instance()->torrents())
        {
            if (!torrent->hasTag(Tag(networkTag())) || !torrent->hasMetadata() || !torrent->isFinished() || torrent->isStopped())
                continue;
            const BitTorrent::InfoHash info = torrent->infoHash();
            QJsonObject item {{u"n"_s, torrent->name()}, {u"s"_s, torrent->totalSize()}, {u"f"_s, torrent->filesCount()}};
            if (info.v1().isValid())
                item[u"1"_s] = info.v1().toString();
            if (info.v2().isValid())
                item[u"2"_s] = info.v2().toString();
            const int size = QJsonDocument(item).toJson(QJsonDocument::Compact).size() + 1;
            if ((chunkBytes + size) > (MAX_PACKET - 300))
            {
                chunks.append(QJsonArray());
                chunkBytes = 0;
            }
            chunks.last().append(item);
            chunkBytes += size;
        }
    }

    QList<QByteArray> packets;
    const int port = BitTorrent::Session::instance()->port();
    for (int i = 0; i < chunks.size(); ++i)
    {
        packets.append(pack({{u"t"_s, u"list"_s}, {u"id"_s, m_id}, {u"pc"_s, m_pc}, {u"port"_s, port}
                , {u"part"_s, i}, {u"parts"_s, static_cast<int>(chunks.size())}, {u"items"_s, chunks[i]}}));
    }
    return packets;
}

void MCShare::LocalNetwork::sendList(const QHostAddress &to, const quint16 port)
{
    const QList<QByteArray> packets = listPackets();
    QCryptographicHash hash {QCryptographicHash::Sha1};
    for (const QByteArray &packet : packets)
    {
        hash.addData(packet);
        if (to.isNull())
            broadcast(packet);
        else
            sendTo(packet, to, port);
    }
    if (to.isNull())
        m_lastListHash = hash.result();
}

void MCShare::LocalNetwork::askForDownloads()
{
    QJsonArray hashes;
    for (const BitTorrent::Torrent *torrent : BitTorrent::Session::instance()->torrents())
    {
        if (torrent->isFinished() || torrent->isStopped())
            continue;
        hashes.append(hashOf(torrent));
        if (hashes.size() >= MAX_HASHES)
            break;
    }
    if (!hashes.isEmpty())
        broadcast(pack({{u"t"_s, u"want"_s}, {u"id"_s, m_id}, {u"h"_s, hashes}}));
}

void MCShare::LocalNetwork::expire()
{
    const QDateTime now = QDateTime::currentDateTimeUtc();
    bool changed = false;
    for (auto pc = m_items.begin(); pc != m_items.end();)
    {
        for (auto item = pc->begin(); item != pc->end();)
        {
            if (item->seen.secsTo(now) > FORGET_AFTER_S)
            {
                item = pc->erase(item);
                changed = true;
            }
            else
            {
                ++item;
            }
        }
        pc = pc->isEmpty() ? m_items.erase(pc) : std::next(pc);
    }
    for (auto it = m_connected.begin(); it != m_connected.end();)
        it = (it->secsTo(now) > RECONNECT_AFTER_S) ? m_connected.erase(it) : std::next(it);
    if (changed)
        emit itemsChanged();
}

void MCShare::LocalNetwork::broadcast(const QByteArray &data)
{
    for (const QNetworkInterface &iface : QNetworkInterface::allInterfaces())
    {
        const auto flags = iface.flags();
        if (!flags.testFlag(QNetworkInterface::IsUp) || !flags.testFlag(QNetworkInterface::IsRunning)
                || !flags.testFlag(QNetworkInterface::CanBroadcast) || flags.testFlag(QNetworkInterface::IsLoopBack))
        {
            continue;
        }
        for (const QNetworkAddressEntry &entry : iface.addressEntries())
        {
            if ((entry.ip().protocol() == QAbstractSocket::IPv4Protocol) && !entry.broadcast().isNull() && isLocal(entry.ip()))
                m_send->writeDatagram(data, entry.broadcast(), PORT);
        }
    }
}

void MCShare::LocalNetwork::sendTo(const QByteArray &data, const QHostAddress &to, const quint16 port)
{
    m_send->writeDatagram(data, to, port);
}

void MCShare::LocalNetwork::readSocket(QUdpSocket *socket)
{
    while (socket->hasPendingDatagrams())
    {
        QByteArray data;
        data.resize(static_cast<qsizetype>(std::max<qint64>(0, std::min<qint64>(socket->pendingDatagramSize(), 65536))));
        QHostAddress from;
        quint16 fromPort = 0;
        const qint64 read = socket->readDatagram(data.data(), data.size(), &from, &fromPort);
        if ((read <= 0) || !isLocal(from))
            continue;
        data.resize(read);
        handle(data, plain(from), fromPort);
    }
}

void MCShare::LocalNetwork::handle(const QByteArray &data, const QHostAddress &from, const quint16 fromPort)
{
    const QJsonObject msg = QJsonDocument::fromJson(data).object();
    if (msg.value(u"mcshare"_s).toInt() != PROTOCOL)
        return;
    const QString id = msg.value(u"id"_s).toString();
    if (id.isEmpty() || (id == m_id) || (id.size() > 64))
        return;
    const QString type = msg.value(u"t"_s).toString();
    const int port = msg.value(u"port"_s).toInt();
    const bool portOK = (port > 0) && (port < 65536);

    if (type == u"ask")
    {
        sendList(from, fromPort);
    }
    else if (type == u"bye")
    {
        if (m_items.remove(id) > 0)
            emit itemsChanged();
    }
    else if (type == u"want")
    {
        // someone at home is downloading something: tell them if we have it
        QJsonArray have;
        for (const QJsonValue &value : limited(msg.value(u"h"_s).toArray()))
        {
            const QString hash = value.toString();
            if (!V1_RE.match(hash).hasMatch() && !V2_RE.match(hash).hasMatch())
                continue;
            const BitTorrent::Torrent *torrent = findTorrent(hash);
            if (torrent && !torrent->isStopped() && torrent->hasMetadata() && (torrent->isFinished() || (torrent->progress() > 0)))
                have.append(hash);
        }
        if (!have.isEmpty())
        {
            sendTo(pack({{u"t"_s, u"have"_s}, {u"id"_s, m_id}, {u"port"_s, BitTorrent::Session::instance()->port()}
                    , {u"h"_s, have}}), from, fromPort);
        }
    }
    else if ((type == u"have") && portOK)
    {
        const QDateTime now = QDateTime::currentDateTimeUtc();
        for (const QJsonValue &value : limited(msg.value(u"h"_s).toArray()))
        {
            const QString hash = value.toString();
            BitTorrent::Torrent *torrent = findTorrent(hash);
            if (!torrent || torrent->isFinished() || torrent->isStopped())
                continue;
            const BitTorrent::PeerAddress peer {from, static_cast<ushort>(port)};
            const QString key = hash + u'|' + peer.toString();
            if (m_connected.contains(key))
                continue;
            m_connected.insert(key, now);
            torrent->connectPeer(peer);
        }
    }
    else if ((type == u"list") && portOK)
    {
        if (!m_items.contains(id) && (m_items.size() >= MAX_PCS))
            return;
        const QString pc = cleanName(msg.value(u"pc"_s).toString());
        const QDateTime now = QDateTime::currentDateTimeUtc();
        QHash<QString, NetworkItem> incoming;
        for (const QJsonValue &value : msg.value(u"items"_s).toArray())
        {
            const QJsonObject obj = value.toObject();
            NetworkItem item;
            item.name = cleanName(obj.value(u"n"_s).toString());
            item.size = static_cast<qint64>(obj.value(u"s"_s).toDouble(-1));
            item.files = obj.value(u"f"_s).toInt(0);
            item.v1 = obj.value(u"1"_s).toString();
            item.v2 = obj.value(u"2"_s).toString();
            if (!item.v1.isEmpty() && !V1_RE.match(item.v1).hasMatch())
                continue;
            if (!item.v2.isEmpty() && !V2_RE.match(item.v2).hasMatch())
                continue;
            if ((item.v1.isEmpty() && item.v2.isEmpty()) || item.name.isEmpty()
                    || (item.size < 0) || (item.size > 1'000'000'000'000'000LL) || (item.files < 1) || (item.files > 10'000'000))
            {
                continue;
            }
            item.pc = pc.isEmpty() ? from.toString() : pc;
            item.ip = from;
            item.port = static_cast<quint16>(port);
            item.seen = now;
            incoming.insert(item.key(), item);
        }

        QHash<QString, NetworkItem> &mine = m_items[id];
        // a list that fits in one packet is the whole list: things they stopped sharing go now
        if (msg.value(u"parts"_s).toInt() == 1)
            mine.clear();
        for (auto it = incoming.cbegin(); it != incoming.cend(); ++it)
        {
            if (mine.contains(it.key()) || (mine.size() < MAX_ITEMS_PER_PC))
                mine.insert(it.key(), it.value());
        }
        if (mine.isEmpty())
            m_items.remove(id);
        emit itemsChanged();
    }
}

// ---- the "On my network" tab ----------------------------------------------------------

MCShare::LocalNetworkWidget::LocalNetworkWidget(LocalNetwork *network, QWidget *parent)
    : QWidget(parent)
    , m_network {network}
{
    auto *layout = new QVBoxLayout(this);
    layout->setSpacing(10);

    auto *title = new QLabel(tr("On my network"));
    QFont font = title->font();
    font.setPointSize(15);
    font.setBold(true);
    title->setFont(font);
    layout->addWidget(title);

    auto *explain = new QLabel(tr("Things other PCs on this Wi-Fi or network share with MC Share. Click Download and it comes "
            "straight from their PC: fast, no link to send around, and it works even when the internet is down."));
    explain->setWordWrap(true);
    layout->addWidget(explain);

    m_problem = new QLabel(tr("MC Share can't listen for other PCs right now, because another program is using port %1. "
            "Your downloads still work, but this list will stay empty. Restarting the PC usually fixes it.").arg(LocalNetwork::PORT));
    m_problem->setWordWrap(true);
    m_problem->setStyleSheet(u"color: #c0392b;"_s);
    m_problem->setVisible(!m_network->isListening());
    layout->addWidget(m_problem);

    m_list = new QTreeWidget;
    m_list->setColumnCount(4);
    m_list->setHeaderLabels({tr("Name"), tr("Size"), tr("Shared by"), {}});
    m_list->setRootIsDecorated(false);
    m_list->setUniformRowHeights(true);
    m_list->header()->setStretchLastSection(false);
    m_list->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    m_list->header()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
    m_list->header()->setSectionResizeMode(2, QHeaderView::ResizeToContents);
    m_list->header()->setSectionResizeMode(3, QHeaderView::ResizeToContents);
    connect(m_list, &QTreeWidget::itemDoubleClicked, this, [this](QTreeWidgetItem *row)
    {
        const QString key = row->data(0, Qt::UserRole).toString();
        for (const NetworkItem &item : m_network->items())
        {
            if ((item.key() + item.ip.toString()) == key)
                return download(item);
        }
    });
    layout->addWidget(m_list, 1);

    m_empty = new QLabel(tr("Nothing shared on your network right now.\n\nWhen someone at home shares a file or folder "
            "in MC Share (and leaves \"Show it on this network\" ticked), it shows up here. Both PCs need MC Share open "
            "and need to be on the same Wi-Fi or router."));
    m_empty->setWordWrap(true);
    m_empty->setAlignment(Qt::AlignCenter);
    layout->addWidget(m_empty, 1);

    auto *bottom = new QHBoxLayout;
    m_showMine = new QCheckBox(tr("Let PCs on this network see what I share (only things you shared with \"Show it on this network\" ticked)"));
    m_showMine->setChecked(isNetworkSharingOn());
    connect(m_showMine, &QCheckBox::toggled, this, [this](const bool on)
    {
        setNetworkSharingOn(on);
        m_network->announceNow();
    });
    auto *again = new QPushButton(UIThemeManager::instance()->getIcon(u"view-refresh"_s), tr("Look again"));
    connect(again, &QPushButton::clicked, m_network, &LocalNetwork::askAround);
    bottom->addWidget(m_showMine, 1);
    bottom->addWidget(again);
    layout->addLayout(bottom);

    connect(m_network, &LocalNetwork::itemsChanged, this, &LocalNetworkWidget::refresh);
    refresh();
}

void MCShare::LocalNetworkWidget::showEvent(QShowEvent *event)
{
    QWidget::showEvent(event);
    m_problem->setVisible(!m_network->isListening());
    m_network->askAround();
    refresh();
}

void MCShare::LocalNetworkWidget::refresh()
{
    const QList<NetworkItem> items = m_network->items();
    m_list->clear();
    for (const NetworkItem &item : items)
    {
        const QString size = (item.files == 1)
                ? Utils::Misc::friendlyUnit(item.size)
                : tr("%1 files, %2").arg(QString::number(item.files), Utils::Misc::friendlyUnit(item.size));
        auto *row = new QTreeWidgetItem(m_list, {item.name, size, item.pc});
        row->setData(0, Qt::UserRole, QString(item.key() + item.ip.toString()));
        row->setToolTip(0, item.name);
        const bool have = (LocalNetwork::findTorrent(item.key()) != nullptr);
        auto *button = new QPushButton(UIThemeManager::instance()->getIcon(u"download"_s)
                , have ? tr("Already in your list") : tr("Download"));
        button->setEnabled(!have);
        connect(button, &QPushButton::clicked, this, [this, item] { download(item); });
        m_list->setItemWidget(row, 3, button);
    }
    m_list->setVisible(!items.isEmpty());
    m_empty->setVisible(items.isEmpty());
}

void MCShare::LocalNetworkWidget::download(const NetworkItem &item)
{
    if (LocalNetwork::findTorrent(item.key()))
    {
        QMessageBox::information(this, tr("Already there"), tr("%1 is already in your list. Look in Downloads or Shared by me.").arg(item.name));
        return;
    }
    emit downloadRequested(item.magnet());
}
