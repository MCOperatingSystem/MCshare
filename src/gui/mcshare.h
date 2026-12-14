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

// MC Share's simple mode: what a person who has never used a torrent app sees.
//  * Clicking a magnet link or .torrent: name, size, where it goes, one Download button.
//  * Share: pick a file or folder, get a link to send. Hidden files are left out, and
//    the home folder or system folders can't be shared at all.
//  * Backup buddies: opens mc-share-buddies (Minecraft worlds only, encrypted).
// Everything else qBittorrent has stays there, behind "Advanced mode" (off by default).

#pragma once

#include <QDialog>

#include "base/bittorrent/addtorrentparams.h"
#include "base/bittorrent/torrentdescriptor.h"
#include "base/path.h"

class QLabel;
class QPushButton;

namespace MCShare
{
    bool isAdvancedMode();
    void setAdvancedMode(bool advanced);

    // pick a file (or folder), check it's safe to share, make the torrent, seed it, show the link
    void share(QWidget *parent, bool folder);

    QString magnetLink(const BitTorrent::TorrentDescriptor &torrentDescr);

    // the tag on everything made with Share, for the "Shared by me" tab
    QString sharedTag();
}

class SimpleAddTorrentDialog final : public QDialog
{
    Q_OBJECT
    Q_DISABLE_COPY_MOVE(SimpleAddTorrentDialog)

public:
    SimpleAddTorrentDialog(const BitTorrent::TorrentDescriptor &torrentDescr
            , const BitTorrent::AddTorrentParams &params, QWidget *parent = nullptr);

    void updateMetadata(const BitTorrent::TorrentInfo &metadata);

signals:
    void torrentAccepted(const BitTorrent::TorrentDescriptor &torrentDescriptor, const BitTorrent::AddTorrentParams &addTorrentParams);
    void torrentRejected(const BitTorrent::TorrentDescriptor &torrentDescriptor);

private:
    void download();
    void pickFolder();
    void showInfo();
    void showFolder();

    BitTorrent::TorrentDescriptor m_torrentDescr;
    BitTorrent::AddTorrentParams m_params;
    Path m_folder;
    QLabel *m_name = nullptr;
    QLabel *m_info = nullptr;
    QLabel *m_where = nullptr;
    QPushButton *m_button = nullptr;
};
