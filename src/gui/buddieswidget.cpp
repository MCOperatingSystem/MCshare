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

#include "buddieswidget.h"

#include <QtSystemDetection>

#ifdef Q_OS_UNIX
#include <unistd.h>
#endif

#include <QApplication>
#include <QClipboard>
#include <QDateTime>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QFrame>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLabel>
#include <QLineEdit>
#include <QLocalSocket>
#include <QMessageBox>
#include <QProcess>
#include <QPushButton>
#include <QScrollArea>
#include <QSpinBox>
#include <QTimer>
#include <QVBoxLayout>

#include "base/global.h"
#include "uithememanager.h"

namespace
{
    QString socketName()
    {
        // (the same name as in buddies/mc-share-buddies)
#ifdef Q_OS_UNIX
        return u"mc-share-buddies-%1"_s.arg(QString::number(::getuid()));
#else
        return u"mc-share-buddies-%1"_s.arg(qEnvironmentVariable("USERNAME"));
#endif
    }

    // On Windows and Mac the service comes inside the app, with the Python it needs
    QString serviceProgram()
    {
#if defined(Q_OS_WIN)
        return QCoreApplication::applicationDirPath() + u"/buddies/mc-share-buddies.exe"_s;
#elif defined(Q_OS_MACOS)
        return QCoreApplication::applicationDirPath() + u"/../Resources/buddies/mc-share-buddies"_s;
#else
        return u"mc-share-buddies"_s;
#endif
    }

    QLabel *wrapLabel(const QString &text)
    {
        auto *label = new QLabel(text);
        label->setWordWrap(true);
        return label;
    }

    QLabel *heading(const QString &text, const int pointSize)
    {
        auto *label = wrapLabel(text);
        QFont font = label->font();
        font.setPointSize(pointSize);
        font.setBold(true);
        label->setFont(font);
        return label;
    }

    void clearLayout(QLayout *layout)
    {
        while (QLayoutItem *item = layout->takeAt(0))
        {
            if (QWidget *w = item->widget())
                w->deleteLater();
            else if (QLayout *l = item->layout())
                clearLayout(l);
            delete item;
        }
    }

    qint64 lastStart = 0;
}

void BuddiesWidget::startService()
{
    // at most every 10 seconds, so a missing or broken service can't pile up processes
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    if ((now - lastStart) < 10)
        return;
    lastStart = now;
    QProcess::startDetached(serviceProgram(), {u"--service"_s});
}

BuddiesWidget::BuddiesWidget(QWidget *parent)
    : QWidget(parent)
    , m_timer {new QTimer(this)}
{
    auto *inner = new QWidget;
    auto *lay = new QVBoxLayout(inner);
    lay->setAlignment(Qt::AlignTop);
    lay->setSpacing(10);

    lay->addWidget(heading(tr("Backup buddies"), 16));
    lay->addWidget(wrapLabel(tr("Pair up with a friend: your Minecraft worlds are kept on their PC, and theirs on yours. "
            "It happens by itself whenever both PCs are on. Only Minecraft worlds are sent, never other files, "
            "and they're encrypted: your buddy can't open them.")));

    auto *codeRow = new QHBoxLayout;
    m_code = new QLineEdit;
    m_code->setReadOnly(true);
    m_code->setFont(QFont(u"monospace"_s));
    auto *copy = new QPushButton(UIThemeManager::instance()->getIcon(u"edit-copy"_s), tr("Copy"));
    connect(copy, &QPushButton::clicked, this, [this, copy]
    {
        QApplication::clipboard()->setText(m_code->text());
        copy->setText(tr("Copied"));
    });
    codeRow->addWidget(new QLabel(tr("Your buddy code:")));
    codeRow->addWidget(m_code, 1);
    codeRow->addWidget(copy);
    lay->addLayout(codeRow);

    auto *add = new QPushButton(UIThemeManager::instance()->getIcon(u"list-add"_s), tr("Add a buddy..."));
    QFont addFont = add->font();
    addFont.setPointSize(addFont.pointSize() + 3);
    addFont.setBold(true);
    add->setFont(addFont);
    add->setMinimumHeight(44);
    connect(add, &QPushButton::clicked, this, &BuddiesWidget::addBuddy);
    lay->addWidget(add);

    m_buddyBox = new QVBoxLayout;
    lay->addLayout(m_buddyBox);

    m_worldsTitle = heading(tr("Your backed up worlds"), 12);
    lay->addWidget(m_worldsTitle);
    m_worldBox = new QVBoxLayout;
    lay->addLayout(m_worldBox);

    m_busy = wrapLabel({});
    lay->addWidget(m_busy);

    auto *buttons = new QHBoxLayout;
    auto *now = new QPushButton(UIThemeManager::instance()->getIcon(u"view-refresh"_s), tr("Back up now"));
    connect(now, &QPushButton::clicked, this, [this] { show(request({{u"cmd"_s, u"backup_now"_s}})); });
    auto *rec = new QPushButton(UIThemeManager::instance()->getIcon(u"object-locked"_s), tr("Recovery code..."));
    connect(rec, &QPushButton::clicked, this, &BuddiesWidget::showRecoveryCode);
    auto *newPc = new QPushButton(UIThemeManager::instance()->getIcon(u"download"_s), tr("Get my worlds back on a new PC..."));
    connect(newPc, &QPushButton::clicked, this, &BuddiesWidget::recover);
    buttons->addWidget(now);
    buttons->addWidget(rec);
    buttons->addWidget(newPc);
    buttons->addStretch();
    lay->addLayout(buttons);

    auto *room = new QHBoxLayout;
    room->addWidget(new QLabel(tr("Room for each buddy's worlds on this PC:")));
    m_quota = new QSpinBox;
    m_quota->setRange(1, 10000);
    m_quota->setSuffix(u" GB"_s);
    m_quota->setValue(50);
    connect(m_quota, &QSpinBox::editingFinished, this, [this]
    {
        request({{u"cmd"_s, u"quota"_s}, {u"gb"_s, m_quota->value()}});
    });
    room->addWidget(m_quota);
    room->addStretch();
    lay->addLayout(room);

    auto *area = new QScrollArea;
    area->setWidgetResizable(true);
    area->setFrameShape(QFrame::NoFrame);
    area->setWidget(inner);
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->addWidget(area);

    m_timer->setInterval(3000);
    connect(m_timer, &QTimer::timeout, this, &BuddiesWidget::refresh);
    // notices (like "your worlds aren't backed up") matter even when the tab isn't open
    auto *noticeTimer = new QTimer(this);
    noticeTimer->setInterval(60000);
    connect(noticeTimer, &QTimer::timeout, this, [this] { if (!isVisible()) request({{u"cmd"_s, u"status"_s}}, true); });
    noticeTimer->start();
}

void BuddiesWidget::showEvent(QShowEvent *event)
{
    QWidget::showEvent(event);
    refresh();
    m_timer->start();
}

void BuddiesWidget::hideEvent(QHideEvent *event)
{
    QWidget::hideEvent(event);
    m_timer->stop();
}

QJsonObject BuddiesWidget::request(const QJsonObject &req, const bool quiet)
{
    QLocalSocket sock;
    sock.connectToServer(socketName());
    if (!sock.waitForConnected(300))
    {
        startService();
        return {{u"ok"_s, false}, {u"offline"_s, true}};
    }
    sock.write(QJsonDocument(req).toJson(QJsonDocument::Compact) + '\n');
    sock.flush();
    QByteArray data;
    while (sock.waitForReadyRead(3000))
    {
        data += sock.readAll();
        if (data.endsWith('\n'))
            break;
    }
    const QJsonObject reply = QJsonDocument::fromJson(data).object();
    for (const QJsonValue &n : reply.value(u"notices"_s).toArray())
    {
        const QJsonArray pair = n.toArray();
        emit notice(pair.at(0).toString(), pair.at(1).toString());
    }
    if (!quiet && !reply.value(u"ok"_s).toBool() && reply.contains(u"error"_s))
        QMessageBox::warning(this, tr("Backup buddies"), reply.value(u"error"_s).toString());
    return reply;
}

void BuddiesWidget::refresh()
{
    show(request({{u"cmd"_s, u"status"_s}}, true));
}

void BuddiesWidget::show(const QJsonObject &status)
{
    if (status.value(u"offline"_s).toBool())
    {
        m_busy->setText(tr("Starting Backup buddies..."));
        return;
    }
    if (!status.contains(u"code"_s))
        return;

    QJsonObject shown = status;
    shown.remove(u"notices"_s);
    shown.remove(u"ok"_s);
    const QByteArray key = QJsonDocument(shown).toJson(QJsonDocument::Compact);
    if (key == m_lastShown)
        return;   // nothing changed: don't rebuild under the mouse
    m_lastShown = key;

    m_code->setText(status.value(u"code"_s).toString());
    if (!m_quota->hasFocus())
        m_quota->setValue(status.value(u"quota_gb"_s).toInt(50));

    clearLayout(m_buddyBox);
    const QJsonArray buddies = status.value(u"buddies"_s).toArray();
    if (buddies.isEmpty())
        m_buddyBox->addWidget(wrapLabel(tr("No buddies yet. Send your buddy code to a friend who has MC Share, and add theirs.")));
    for (const QJsonValue &v : buddies)
    {
        const QJsonObject b = v.toObject();
        const QString buddyKey = b.value(u"key"_s).toString();
        const QString name = b.value(u"name"_s).toString();
        auto *card = new QFrame;
        card->setFrameShape(QFrame::StyledPanel);
        auto *cl = new QVBoxLayout(card);
        auto *top = new QHBoxLayout;
        top->addWidget(heading(name, 12), 1);
        auto *rename = new QPushButton(tr("Rename..."));
        connect(rename, &QPushButton::clicked, this, [this, buddyKey, name]
        {
            bool ok = false;
            const QString text = QInputDialog::getText(this, tr("Rename"), tr("Name:"), QLineEdit::Normal, name, &ok);
            if (ok && !text.trimmed().isEmpty())
                show(request({{u"cmd"_s, u"rename"_s}, {u"key"_s, buddyKey}, {u"name"_s, text}}));
        });
        auto *remove = new QPushButton(tr("Remove..."));
        connect(remove, &QPushButton::clicked, this, [this, buddyKey, name]
        {
            const auto answer = QMessageBox::question(this, tr("Remove buddy")
                    , tr("Stop being backup buddies with %1? %1's worlds are deleted from this PC, and yours stop going to %1's PC.").arg(name)
                    , (QMessageBox::Yes | QMessageBox::Cancel), QMessageBox::Cancel);
            if (answer == QMessageBox::Yes)
                show(request({{u"cmd"_s, u"remove"_s}, {u"key"_s, buddyKey}}));
        });
        top->addWidget(rename);
        top->addWidget(remove);
        cl->addLayout(top);
        cl->addWidget(wrapLabel(tr("Your worlds: %1").arg(b.value(u"mine"_s).toString())));
        cl->addWidget(wrapLabel(tr("%1's worlds: %2").arg(name, b.value(u"theirs"_s).toString())));
        m_buddyBox->addWidget(card);
    }

    clearLayout(m_worldBox);
    const QJsonArray worlds = status.value(u"worlds"_s).toArray();
    m_worldsTitle->setVisible(!worlds.isEmpty());
    for (const QJsonValue &v : worlds)
    {
        const QJsonObject w = v.toObject();
        const QString id = w.value(u"id"_s).toString();
        auto *row = new QHBoxLayout;
        const QString when = QDateTime::fromSecsSinceEpoch(static_cast<qint64>(w.value(u"time"_s).toDouble())).toString(u"d MMM HH:mm"_s);
        QString text = u"%1  ·  %2  ·  %3"_s.arg(w.value(u"label"_s).toString(), w.value(u"size"_s).toString(), when);
        if (w.value(u"gone"_s).toBool())
            text += tr("  (deleted on this PC, kept 30 days)");
        row->addWidget(new QLabel(text), 1);
        auto *put = new QPushButton(tr("Put back"));
        put->setToolTip(tr("Adds a copy of the backed up world next to your worlds. Nothing is overwritten."));
        connect(put, &QPushButton::clicked, this, [this, id]
        {
            const QJsonObject r = request({{u"cmd"_s, u"restore"_s}, {u"id"_s, id}});
            if (r.value(u"ok"_s).toBool())
                QMessageBox::information(this, tr("Put back"), tr("The world is back, as a copy:\n%1").arg(r.value(u"folder"_s).toString()));
        });
        row->addWidget(put);
        m_worldBox->addLayout(row);
    }

    const QString restore = status.value(u"restore"_s).toString();
    m_busy->setText(restore.isEmpty() ? status.value(u"busy"_s).toString() : restore);
}

void BuddiesWidget::addBuddy()
{
    QDialog dialog {this};
    dialog.setWindowTitle(tr("Add a buddy"));
    auto *form = new QFormLayout(&dialog);
    auto *name = new QLineEdit;
    name->setPlaceholderText(tr("Their name"));
    auto *code = new QLineEdit;
    code->setPlaceholderText(tr("Their buddy code"));
    form->addRow(wrapLabel(tr("Ask your friend for the buddy code in their MC Share (Backup buddies tab). They add yours too.")));
    form->addRow(tr("Name:"), name);
    form->addRow(tr("Buddy code:"), code);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText(tr("Add buddy"));
    form->addRow(bb);
    connect(bb, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(bb, &QDialogButtonBox::accepted, &dialog, [this, &dialog, name, code]
    {
        const QJsonObject r = request({{u"cmd"_s, u"add"_s}, {u"name"_s, name->text()}, {u"code"_s, code->text()}});
        if (r.value(u"offline"_s).toBool())
        {
            QMessageBox::warning(&dialog, tr("Add a buddy"), tr("Backup buddies is still starting. Try again in a few seconds."));
            return;
        }
        if (r.value(u"ok"_s).toBool())
        {
            show(r);
            dialog.accept();
        }
    });
    dialog.exec();
}

void BuddiesWidget::showRecoveryCode()
{
    const QJsonObject r = request({{u"cmd"_s, u"recovery_code"_s}});
    if (!r.value(u"ok"_s).toBool())
        return;
    QMessageBox::information(this, tr("Recovery code")
            , tr("If this PC breaks, this code gets your worlds back from a buddy on a new PC. "
                 "Write it down and keep it somewhere safe. Anyone with it can open your backups.\n\n%1")
                .arg(r.value(u"code"_s).toString()));
}

void BuddiesWidget::recover()
{
    QDialog dialog {this};
    dialog.setWindowTitle(tr("Get my worlds back"));
    auto *form = new QFormLayout(&dialog);
    form->addRow(wrapLabel(tr("Type your recovery code from your old PC, and the buddy code of a friend who kept your worlds. "
            "Their PC has to be on with MC Share running.")));
    auto *rec = new QLineEdit;
    auto *name = new QLineEdit;
    auto *code = new QLineEdit;
    form->addRow(tr("Your recovery code:"), rec);
    form->addRow(tr("Buddy's name:"), name);
    form->addRow(tr("Buddy's code:"), code);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText(tr("Get my worlds"));
    form->addRow(bb);
    connect(bb, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    connect(bb, &QDialogButtonBox::accepted, &dialog, [this, &dialog, rec, name, code]
    {
        const auto answer = QMessageBox::question(&dialog, tr("Get my worlds back")
                , tr("This PC takes over your old PC's backups (and its buddy code). Only do this on a new PC, or if this PC lost its worlds. Go on?")
                , (QMessageBox::Yes | QMessageBox::Cancel), QMessageBox::Cancel);
        if (answer != QMessageBox::Yes)
            return;
        const QJsonObject r = request({{u"cmd"_s, u"recover"_s}, {u"recovery"_s, rec->text()}
                , {u"name"_s, name->text()}, {u"code"_s, code->text()}});
        if (r.value(u"ok"_s).toBool())
        {
            show(r);
            dialog.accept();
        }
    });
    dialog.exec();
}
