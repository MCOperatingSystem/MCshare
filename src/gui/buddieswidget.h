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

// The "Backup buddies" tab of MC Share's window. The backups themselves are done by the
// mc-share-buddies service (buddies/), which this tab starts and talks to over a local
// socket. Only Minecraft worlds are ever backed up; there's nothing here to add files.

#pragma once

#include <QJsonObject>
#include <QWidget>

class QLabel;
class QLineEdit;
class QSpinBox;
class QTimer;
class QVBoxLayout;

class BuddiesWidget final : public QWidget
{
    Q_OBJECT
    Q_DISABLE_COPY_MOVE(BuddiesWidget)

public:
    explicit BuddiesWidget(QWidget *parent = nullptr);

    static void startService();

signals:
    void notice(const QString &title, const QString &text);

protected:
    void showEvent(QShowEvent *event) override;
    void hideEvent(QHideEvent *event) override;

private:
    QJsonObject request(const QJsonObject &req, bool quiet = false);
    void refresh();
    void show(const QJsonObject &status);
    void addBuddy();
    void recover();
    void showRecoveryCode();

    QTimer *m_timer = nullptr;
    QLineEdit *m_code = nullptr;
    QVBoxLayout *m_buddyBox = nullptr;
    QVBoxLayout *m_worldBox = nullptr;
    QLabel *m_worldsTitle = nullptr;
    QLabel *m_busy = nullptr;
    QSpinBox *m_quota = nullptr;
    QByteArray m_lastShown;
};
