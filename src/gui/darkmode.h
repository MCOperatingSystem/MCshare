// Dark mode for a Qt app on every Linux desktop, not only KDE.
// On GNOME and others Qt often says "light" even when the computer is set to dark, so the
// desktop itself is asked first. The other MC OS apps have the same code in dark_mode.py.
#pragma once

#include <QApplication>
#include <QColor>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDBusVariant>
#include <QPalette>
#include <QProcess>
#include <QString>
#include <QStyleHints>

namespace DarkMode
{
inline bool isDark()
{
    return qApp->palette().color(QPalette::Window).lightness() < 128;
}

inline QString desktopSetting(const QString &key)
{
    QProcess p;
    p.start(QStringLiteral("gsettings"), {QStringLiteral("get"), QStringLiteral("org.gnome.desktop.interface"), key});
    if (!p.waitForFinished(4000) || (p.exitStatus() != QProcess::NormalExit) || (p.exitCode() != 0))
        return {};
    return QString::fromUtf8(p.readAllStandardOutput()).toLower();
}

// Dark unless the computer asks for light
inline bool wantsDark()
{
    const QString byHand = qEnvironmentVariable("MCOS_THEME");
    if (!byHand.isEmpty())
        return byHand == QLatin1String("dark");
    const Qt::ColorScheme hint = qApp->styleHints()->colorScheme();
    if (hint == Qt::ColorScheme::Dark)
        return true;

    // the desktop portal (GNOME, KDE, Xfce, Cinnamon...): 1 = dark, 2 = light, 0 = no preference
    QDBusMessage ask = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.portal.Desktop"), QStringLiteral("/org/freedesktop/portal/desktop"), QStringLiteral("org.freedesktop.portal.Settings"), QStringLiteral("Read"));
    ask << QStringLiteral("org.freedesktop.appearance") << QStringLiteral("color-scheme");
    const QDBusReply<QDBusVariant> reply = QDBusConnection::sessionBus().call(ask, QDBus::Block, 2000);
    if (reply.isValid()) {
        QVariant value = reply.value().variant();
        if (value.canConvert<QDBusVariant>()) // Read wraps its answer twice
            value = value.value<QDBusVariant>().variant();
        if (value.toUInt() == 1)
            return true;
        if (value.toUInt() == 2)
            return false;
    }

    // KDE and LXQt tell Qt themselves
    const QString desktop = qEnvironmentVariable("XDG_CURRENT_DESKTOP").toLower();
    if (desktop.contains(QLatin1String("kde")) || desktop.contains(QLatin1String("lxqt")))
        return hint != Qt::ColorScheme::Light;

    // no portal: the setting itself
    const QString scheme = desktopSetting(QStringLiteral("color-scheme"));
    return scheme.contains(QLatin1String("dark")) || !scheme.contains(QLatin1String("light"));
}

// A theme that is dark already is left alone
inline void apply()
{
    if (isDark() || !wantsDark())
        return;
#if QT_VERSION >= QT_VERSION_CHECK(6, 8, 0)
    qApp->styleHints()->setColorScheme(Qt::ColorScheme::Dark);
#endif
    QApplication::setStyle(QStringLiteral("Fusion"));
    const struct {
        QPalette::ColorRole role;
        QRgb color;
    } colors[] = {
        {QPalette::Window, 0xff2d2d30},
        {QPalette::WindowText, 0xffebebeb},
        {QPalette::Base, 0xff1e1e20},
        {QPalette::AlternateBase, 0xff2d2d30},
        {QPalette::ToolTipBase, 0xff1e1e20},
        {QPalette::ToolTipText, 0xffebebeb},
        {QPalette::Text, 0xffebebeb},
        {QPalette::Button, 0xff3a3a3e},
        {QPalette::ButtonText, 0xffebebeb},
        {QPalette::BrightText, 0xffff5050},
        {QPalette::Link, 0xff5aa0ff},
        {QPalette::Highlight, 0xff2678d2},
        {QPalette::HighlightedText, 0xffffffff},
        {QPalette::PlaceholderText, 0xff96969b},
        {QPalette::Light, 0xff505055},
        {QPalette::Midlight, 0xff414146},
        {QPalette::Mid, 0xff6e6e73},
        {QPalette::Dark, 0xff19191b},
        {QPalette::Shadow, 0xff000000},
    };
    QPalette palette;
    for (const auto &c : colors)
        palette.setColor(c.role, QColor(c.color));
    for (const QPalette::ColorRole role : {QPalette::WindowText, QPalette::Text, QPalette::ButtonText})
        palette.setColor(QPalette::Disabled, role, QColor(0xff78787d));
    qApp->setPalette(palette);
}
}
