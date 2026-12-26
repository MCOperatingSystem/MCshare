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

#include "mcshare.h"

#include <libtorrent/magnet_uri.hpp>

#include <QApplication>
#include <QCheckBox>
#include <QClipboard>
#include <QDir>
#include <QDirIterator>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QProgressDialog>
#include <QPushButton>
#include <QStandardPaths>
#include <QThreadPool>
#include <QVBoxLayout>

#include "base/bittorrent/infohash.h"
#include "base/bittorrent/session.h"
#include "base/bittorrent/torrentcreator.h"
#include "base/bittorrent/torrentinfo.h"
#include "base/global.h"
#include "base/profile.h"
#include "base/settingsstorage.h"
#include "base/tag.h"
#include "base/utils/fs.h"
#include "base/utils/misc.h"
#include "mcsharelan.h"
#include "uithememanager.h"
#include "utils.h"

namespace
{
    const QString ADVANCED_KEY = u"MCShare/AdvancedMode"_s;

    // Public trackers, so people find each other quickly (the DHT finds them too)
    const QStringList TRACKERS =
    {
        u"udp://tracker.opentrackr.org:1337/announce"_s,
        u"udp://open.demonii.com:1337/announce"_s,
        u"udp://open.stealth.si:80/announce"_s,
        u"udp://exodus.desync.com:6969/announce"_s,
        u"udp://tracker.torrent.eu.org:451/announce"_s
    };

    QLabel *bigLabel(const QString &text, int pointSize)
    {
        auto *label = new QLabel(text);
        QFont font = label->font();
        font.setPointSize(pointSize);
        font.setBold(true);
        label->setFont(font);
        label->setWordWrap(true);
        return label;
    }

    QPushButton *bigButton(const QString &icon, const QString &text)
    {
        auto *button = new QPushButton(UIThemeManager::instance()->getIcon(icon), text);
        QFont font = button->font();
        font.setPointSize(font.pointSize() + 4);
        font.setBold(true);
        button->setFont(font);
        button->setMinimumHeight(48);
        return button;
    }

    // Folders nobody should share by accident: the whole home folder, the system,
    // and the folders where programs keep settings, passwords and keys.
    QString whyNotShareable(const QString &path)
    {
        const QString clean = QDir::cleanPath(QFileInfo(path).absoluteFilePath());
        const QString home = QDir::cleanPath(QDir::homePath());
        if ((clean == home) || QDir(clean).isRoot())
            return QObject::tr("That's a whole drive or your whole home folder. Pick the file or folder you want to send instead.");
#if defined(Q_OS_WIN)
        QStringList systemDirs {QFileInfo(home).path()};
        for (const char *name : {"SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"})
        {
            if (const QString dir = qEnvironmentVariable(name); !dir.isEmpty())
                systemDirs.append(QDir::cleanPath(QDir::fromNativeSeparators(dir)));
        }
        const Qt::CaseSensitivity sensitivity = Qt::CaseInsensitive;
#elif defined(Q_OS_MACOS)
        const QStringList systemDirs {u"/System"_s, u"/Library"_s, u"/Applications"_s, u"/Users"_s, u"/private"_s
                , u"/etc"_s, u"/usr"_s, u"/var"_s, u"/bin"_s, u"/sbin"_s, u"/dev"_s, u"/opt"_s, u"/cores"_s};
        const Qt::CaseSensitivity sensitivity = Qt::CaseInsensitive;
#else
        const QStringList systemDirs {u"/etc"_s, u"/usr"_s, u"/var"_s, u"/boot"_s, u"/root"_s, u"/proc"_s
                , u"/sys"_s, u"/dev"_s, u"/bin"_s, u"/sbin"_s, u"/lib"_s, u"/lib64"_s, u"/opt"_s, u"/srv"_s, u"/home"_s};
        const Qt::CaseSensitivity sensitivity = Qt::CaseSensitive;
#endif
        for (const QString &dir : systemDirs)
        {
            if ((clean.compare(dir, sensitivity) == 0)
                || (clean.startsWith((dir + u'/'), sensitivity) && !clean.startsWith((home + u'/'), sensitivity)))
                return QObject::tr("That's part of the system, not your own files. It can't be shared.");
        }
        const QString rel = QDir(home).relativeFilePath(clean);
        if (!rel.startsWith(u".."_s) && (rel.startsWith(u'.') || rel.contains(u"/."_s)))
            return QObject::tr("That's a hidden folder where programs keep settings and passwords. It can't be shared.");
#if defined(Q_OS_WIN)
        const QString programFolder = u"AppData"_s;
#elif defined(Q_OS_MACOS)
        const QString programFolder = u"Library"_s;
#endif
#if defined(Q_OS_WIN) || defined(Q_OS_MACOS)
        if ((rel.compare(programFolder, Qt::CaseInsensitive) == 0) || rel.startsWith((programFolder + u'/'), Qt::CaseInsensitive))
            return QObject::tr("That's a hidden folder where programs keep settings and passwords. It can't be shared.");
#endif
        return {};
    }

    struct FolderSummary
    {
        qint64 files = 0;
        qint64 bytes = 0;
    };

    FolderSummary summarize(const QString &path)
    {
        FolderSummary s;
        const QFileInfo info {path};
        if (info.isFile())
        {
            s.files = 1;
            s.bytes = info.size();
            return s;
        }
        // hidden files are left out of shares, so they aren't counted either
        QDirIterator it {path, QDir::Files | QDir::NoDotAndDotDot, QDirIterator::Subdirectories};
        while (it.hasNext())
        {
            it.next();
            ++s.files;
            s.bytes += it.fileInfo().size();
        }
        return s;
    }

    class ShareLinkDialog final : public QDialog
    {
    public:
        ShareLinkDialog(const QString &name, const QString &link, const Path &torrentFile, const bool onNetwork, QWidget *parent)
            : QDialog(parent)
        {
            setWindowTitle(tr("Sharing %1").arg(name));
            setMinimumWidth(520);
            auto *layout = new QVBoxLayout(this);
            layout->setSpacing(10);
            layout->addWidget(bigLabel(name, 15));
            auto *explain = new QLabel(tr("Send this link to anyone. They click it and download it from your PC, as long as MC Share is open."));
            explain->setWordWrap(true);
            layout->addWidget(explain);
            if (onNetwork)
            {
                auto *home = new QLabel(tr("PCs at home on the same Wi-Fi or router also see it in their <b>On my network</b> tab, no link needed."));
                home->setWordWrap(true);
                layout->addWidget(home);
            }
            auto *linkEdit = new QLineEdit(link);
            linkEdit->setReadOnly(true);
            layout->addWidget(linkEdit);
            auto *copy = bigButton(u"edit-copy"_s, tr("Copy link"));
            connect(copy, &QPushButton::clicked, this, [copy, link]
            {
                QApplication::clipboard()->setText(link);
                copy->setText(tr("Copied! Paste it in a message to your friend."));
            });
            layout->addWidget(copy);
            auto *save = new QPushButton(UIThemeManager::instance()->getIcon(u"document-save"_s), tr("Save as a .torrent file instead..."));
            connect(save, &QPushButton::clicked, this, [this, name, torrentFile]
            {
                const QString target = QFileDialog::getSaveFileName(this, tr("Save .torrent file")
                        , QDir(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)).filePath(name + u".torrent")
                        , tr("Torrent files (*.torrent)"));
                if (!target.isEmpty())
                {
                    QFile::remove(target);
                    QFile::copy(torrentFile.data(), target);
                }
            });
            layout->addWidget(save);
            auto *close = new QPushButton(tr("Done"));
            connect(close, &QPushButton::clicked, this, &QDialog::accept);
            layout->addWidget(close);
            copy->setFocus();
        }
    };
}

bool MCShare::isAdvancedMode()
{
    return SettingsStorage::instance()->loadValue<bool>(ADVANCED_KEY, false);
}

void MCShare::setAdvancedMode(const bool advanced)
{
    SettingsStorage::instance()->storeValue(ADVANCED_KEY, advanced);
}

QString MCShare::magnetLink(const BitTorrent::TorrentDescriptor &torrentDescr)
{
    return QString::fromStdString(lt::make_magnet_uri(torrentDescr.ltAddTorrentParams()));
}

QString MCShare::sharedTag()
{
    return u"Shared by me"_s;
}

void MCShare::share(QWidget *parent, const bool folder)
{
    const QString home = QDir::homePath();
    const QString path = folder
            ? QFileDialog::getExistingDirectory(parent, QObject::tr("Pick a folder to share"), home)
            : QFileDialog::getOpenFileName(parent, QObject::tr("Pick a file to share"), home);
    if (path.isEmpty())
        return;

    if (const QString why = whyNotShareable(path); !why.isEmpty())
    {
        QMessageBox::warning(parent, QObject::tr("Can't share that"), why);
        return;
    }

    const FolderSummary summary = summarize(path);
    if (summary.files == 0)
    {
        QMessageBox::warning(parent, QObject::tr("Nothing to share"), QObject::tr("That folder is empty."));
        return;
    }

    const QString name = QFileInfo(path).fileName();
    const QString what = (summary.files == 1)
            ? QObject::tr("%1 (%2)").arg(name, Utils::Misc::friendlyUnit(summary.bytes))
            : QObject::tr("%1: %2 files, %3").arg(name, QString::number(summary.files), Utils::Misc::friendlyUnit(summary.bytes));
    QMessageBox ask {QMessageBox::Question, QObject::tr("Share this?")
            , QObject::tr("Anyone who gets the link can download:\n\n%1\n\nOnly share things you're OK with others having. Share it?").arg(what)
            , (QMessageBox::Yes | QMessageBox::Cancel), parent};
    ask.setDefaultButton(QMessageBox::Yes);
    // people at home (same Wi-Fi or router) can then grab it from their "On my network" tab
    auto *onNetwork = new QCheckBox(QObject::tr("Show it on this network too, so PCs at home can download it without the link"));
    onNetwork->setChecked(MCShare::isNetworkSharingOn());
    ask.setCheckBox(onNetwork);
    if (ask.exec() != QMessageBox::Yes)
        return;
    const bool showOnNetwork = onNetwork->isChecked();
    if (showOnNetwork && !MCShare::isNetworkSharingOn())
        MCShare::setNetworkSharingOn(true);

    const Path sharedDir = specialFolderLocation(SpecialFolder::Data) / Path(u"shared"_s);
    Utils::Fs::mkpath(sharedDir);
    Path torrentFile = sharedDir / Path(name + u".torrent"_s);
    for (int i = 2; torrentFile.exists(); ++i)
        torrentFile = sharedDir / Path(u"%1 (%2).torrent"_s.arg(name, QString::number(i)));

    BitTorrent::TorrentCreatorParams params;
    params.ignoreDotfiles = true;   // hidden files never go out
    params.isPrivate = false;
    params.sourcePath = Path(path);
    params.torrentFilePath = torrentFile;
    params.trackers = TRACKERS;
    params.comment = QObject::tr("Shared with MC Share");

    auto *progress = new QProgressDialog(QObject::tr("Getting %1 ready to share...").arg(name), QObject::tr("Cancel"), 0, 100, parent);
    progress->setWindowTitle(QObject::tr("Share"));
    progress->setAttribute(Qt::WA_DeleteOnClose);
    progress->setMinimumDuration(0);
    progress->show();

    auto *creator = new BitTorrent::TorrentCreator(params);
    QObject::connect(progress, &QProgressDialog::canceled, creator, &BitTorrent::TorrentCreator::requestInterruption);
    QObject::connect(creator, &BitTorrent::TorrentCreator::progressUpdated, progress, &QProgressDialog::setValue);
    QObject::connect(creator, &BitTorrent::TorrentCreator::creationFailure, progress, [progress, parent](const QString &msg)
    {
        progress->close();
        QMessageBox::warning(parent, QObject::tr("Couldn't share it"), QObject::tr("Something went wrong: %1").arg(msg));
    });
    QObject::connect(creator, &BitTorrent::TorrentCreator::creationSuccess, progress
            , [progress, parent, name, showOnNetwork](const BitTorrent::TorrentCreatorResult &result)
    {
        progress->close();
        const auto loadResult = BitTorrent::TorrentDescriptor::loadFromFile(result.torrentFilePath);
        if (!loadResult)
        {
            QMessageBox::warning(parent, QObject::tr("Couldn't share it"), loadResult.error());
            return;
        }
        BitTorrent::AddTorrentParams addParams;
        addParams.addStopped = false;
        addParams.contentLayout = BitTorrent::TorrentContentLayout::Original;
        addParams.savePath = result.savePath;
        addParams.seedMode = true;
        addParams.stopCondition = BitTorrent::Torrent::StopCondition::None;
        addParams.useAutoTMM = false;
        addParams.useDownloadPath = false;
        // shared things keep being shared until the person removes them
        addParams.shareLimits = {
            .ratioLimit = BitTorrent::NO_RATIO_LIMIT,
            .seedingTimeLimit = BitTorrent::NO_SEEDING_TIME_LIMIT,
            .inactiveSeedingTimeLimit = BitTorrent::NO_SEEDING_TIME_LIMIT
        };
        addParams.tags.insert(Tag(MCShare::sharedTag()));
        if (showOnNetwork)
            addParams.tags.insert(Tag(MCShare::networkTag()));
        BitTorrent::Session::instance()->addTorrent(loadResult.value(), addParams);

        auto *dialog = new ShareLinkDialog(name, MCShare::magnetLink(loadResult.value()), result.torrentFilePath, showOnNetwork, parent);
        dialog->setAttribute(Qt::WA_DeleteOnClose);
        dialog->show();
    });
    QThreadPool::globalInstance()->start(creator);
}

// ---- clicking a link ----------------------------------------------------------------

SimpleAddTorrentDialog::SimpleAddTorrentDialog(const BitTorrent::TorrentDescriptor &torrentDescr
        , const BitTorrent::AddTorrentParams &params, QWidget *parent)
    : QDialog(parent)
    , m_torrentDescr {torrentDescr}
    , m_params {params}
{
    setWindowTitle(u"MC Share"_s);
    setMinimumWidth(480);

    m_folder = m_params.savePath.isEmpty() ? BitTorrent::Session::instance()->savePath() : m_params.savePath;
    if (m_folder.isEmpty())
        m_folder = Path(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation));

    auto *layout = new QVBoxLayout(this);
    layout->setSpacing(12);
    m_name = bigLabel({}, 15);
    m_info = new QLabel;
    m_info->setWordWrap(true);
    layout->addWidget(m_name);
    layout->addWidget(m_info);

    auto *whereRow = new QHBoxLayout;
    m_where = new QLabel;
    m_where->setWordWrap(true);
    auto *change = new QPushButton(tr("Change..."));
    connect(change, &QPushButton::clicked, this, &SimpleAddTorrentDialog::pickFolder);
    whereRow->addWidget(m_where, 1);
    whereRow->addWidget(change);
    layout->addLayout(whereRow);

    m_button = bigButton(u"download"_s, tr("Download"));
    m_button->setDefault(true);
    connect(m_button, &QPushButton::clicked, this, &SimpleAddTorrentDialog::download);
    layout->addWidget(m_button);

    connect(this, &QDialog::rejected, this, [this] { emit torrentRejected(m_torrentDescr); });

    showInfo();
    showFolder();
    m_button->setFocus();
}

void SimpleAddTorrentDialog::updateMetadata(const BitTorrent::TorrentInfo &metadata)
{
    if (m_torrentDescr.info() || !metadata.isValid() || !metadata.matchesInfoHash(m_torrentDescr.infoHash()))
        return;
    m_torrentDescr.setTorrentInfo(metadata);
    showInfo();
}

void SimpleAddTorrentDialog::showInfo()
{
    const auto &info = m_torrentDescr.info();
    QString name = info ? info->name() : m_torrentDescr.name();
    if (name.isEmpty())
        name = tr("Something to download");
    m_name->setText(name);
    if (!info)
    {
        m_info->setText(tr("Looking for people who have it... You can click Download right away."));
        return;
    }
    const int files = info->filesCount();
    m_info->setText((files == 1)
            ? Utils::Misc::friendlyUnit(info->totalSize())
            : tr("%1 files, %2").arg(QString::number(files), Utils::Misc::friendlyUnit(info->totalSize())));
}

void SimpleAddTorrentDialog::showFolder()
{
    QString shown = m_folder.toString();
    const QString home = QDir::homePath();
    if (shown.startsWith(home))
        shown = u"~"_s + shown.mid(home.size());
    m_where->setText(tr("Saves to: <b>%1</b>").arg(shown.toHtmlEscaped()));
}

void SimpleAddTorrentDialog::pickFolder()
{
    const QString dir = QFileDialog::getExistingDirectory(this, tr("Where should it go?"), m_folder.data());
    if (dir.isEmpty())
        return;
    if (!QFileInfo(dir).isWritable())
    {
        QMessageBox::warning(this, tr("Can't save there"), tr("MC Share isn't allowed to save in that folder. Pick one of your own folders."));
        return;
    }
    m_folder = Path(dir);
    showFolder();
}

void SimpleAddTorrentDialog::download()
{
    if (!Utils::Fs::mkpath(m_folder) || !QFileInfo(m_folder.data()).isWritable())
    {
        QMessageBox::warning(this, tr("Can't save there"), tr("MC Share can't save in that folder. Pick another one."));
        return;
    }
    BitTorrent::AddTorrentParams params = m_params;
    params.savePath = m_folder;
    params.useAutoTMM = false;
    params.useDownloadPath = false;
    params.addStopped = false;
    params.contentLayout = BitTorrent::TorrentContentLayout::Original;
    disconnect(this, &QDialog::rejected, this, nullptr);
    emit torrentAccepted(m_torrentDescr, params);
    accept();
}
