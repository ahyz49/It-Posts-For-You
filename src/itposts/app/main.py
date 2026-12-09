"""Starts the desktop app:  py -m itposts.app   (the installer's shortcut runs the same)."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from itposts import APP_NAME, __version__, paths
from itposts.app.single import SingleInstance, ask_running_copy_to_show, server_name
from itposts.app.window import MainWindow, app_icon
from itposts.db import open_db
from itposts.log import get_logger, setup_logging


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())

    name = server_name()
    if ask_running_copy_to_show(name):
        return 0                              # the open window comes to the front instead
    setup_logging(paths.log_dir())
    log = get_logger()
    log.info("%s %s started", APP_NAME, __version__)

    store = open_db(paths.db_path())
    single = SingleInstance(name, app)
    window = MainWindow(store)
    single.show_requested.connect(window.bring_to_front)
    window.show()
    try:
        return app.exec()
    finally:
        store.close()
        log.info("%s closed", APP_NAME)


if __name__ == "__main__":
    sys.exit(main())
