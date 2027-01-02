if (SYSTEMD)
    if (NOT SYSTEMD_SERVICES_INSTALL_DIR)
        find_package(Systemd)
        if (NOT SYSTEMD_FOUND)
            message(
                FATAL_ERROR
                "Could not locate systemd services install dir."
                " Either pass the -DSYSTEMD_SERVICES_INSTALL_DIR=/path/to/systemd/services option"
                " or install systemd pkg-config"
            )
        endif()
    endif()
    set(EXPAND_BINDIR ${CMAKE_INSTALL_FULL_BINDIR})
    configure_file(systemd/qbittorrent-nox@.service.in ${CMAKE_CURRENT_BINARY_DIR}/qbittorrent-nox@.service @ONLY)
    install(FILES "${CMAKE_CURRENT_BINARY_DIR}/qbittorrent-nox@.service"
        DESTINATION ${SYSTEMD_SERVICES_INSTALL_DIR}
        COMPONENT data
    )
endif()

# MC Share: installs as its own program (mc-share), so it can sit next to a real
# qBittorrent. No qBittorrent logo or man pages are installed; Backup buddies comes along.
if (GUI)
    install(FILES mc-share.desktop
        DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/applications
        COMPONENT data
    )
    # MC Share's own icon, drawn by the MC OS maintainer
    install(FILES mc-share.svg
        DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/icons/hicolor/scalable/apps
        COMPONENT data
    )
    install(FILES ${PROJECT_SOURCE_DIR}/buddies/mc-share-buddies-background.desktop
        DESTINATION ${CMAKE_INSTALL_FULL_SYSCONFDIR}/xdg/autostart
        COMPONENT data
    )
    install(PROGRAMS ${PROJECT_SOURCE_DIR}/buddies/mc-share-buddies
        DESTINATION ${CMAKE_INSTALL_BINDIR}
        COMPONENT runtime
    )
    install(DIRECTORY ${PROJECT_SOURCE_DIR}/buddies/mcshare
        DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/mc-share-buddies
        COMPONENT runtime
        PATTERN "__pycache__" EXCLUDE
    )
endif()
