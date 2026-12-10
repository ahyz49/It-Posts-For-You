"""Starts the desktop app:  py -m itposts.app   (the installer's shortcut runs the same)."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from itposts import APP_NAME, __version__, paths, startup
from itposts.app.activity import open_folder
from itposts.app.engine import PostingEngine
from itposts.app.errors import crash_message, install_crash_handler, plain_error
from itposts.app.single import SingleInstance, ask_running_copy_to_show, server_name
from itposts.app.tray import Tray
from itposts.app.window import MainWindow, app_icon
from itposts.cli_plan import build_scheduler
from itposts.db import open_db
from itposts.log import get_logger, setup_logging
from itposts.vault import Vault


def show_problem(text: str, title: str = "Something went wrong") -> None:
    """A friendly message with a way to the log files (the details are there)."""
    box = QMessageBox(QMessageBox.Icon.Warning, f"{APP_NAME}: {title.lower()}", text)
    logs = box.addButton("Open log folder", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Ok)
    box.exec()
    if isinstance(box.clickedButton(), QPushButton) and box.clickedButton() is logs:
        open_folder(paths.log_dir())


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    try:
        return _run(app, argv)
    except Exception as e:  # noqa: BLE001 - the app couldn't start: say so instead of vanishing
        get_logger().exception("%s couldn't start", APP_NAME)
        show_problem(f"{APP_NAME} couldn't start. {plain_error(e)}", "Couldn't start")
        return 1


def _run(app: QApplication, argv: list[str] | None) -> int:
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())

    name = server_name()
    if ask_running_copy_to_show(name):
        return 0                              # the open window comes to the front instead
    setup_logging(paths.log_dir())
    log = get_logger()
    install_crash_handler(lambda text: show_problem(crash_message(text)), paths.log_dir())
    log.info("%s %s started", APP_NAME, __version__)

    store = open_db(paths.db_path())
    single = SingleInstance(name, app)
    window = MainWindow(store)
    single.show_requested.connect(window.bring_to_front)

    vault = Vault()
    engine = PostingEngine(paths.db_path(), lambda s: build_scheduler(s, vault), paths.run_lock_path())
    window.attach_engine(engine)
    app.setQuitOnLastWindowClosed(False)      # closing the window leaves posting running in the tray
    tray = Tray(window, engine, quit_app=app.quit)
    engine.start()
    startup.sync(paths.Settings.load().start_with_windows)   # keeps the sign-in entry up to date
    args = sys.argv[1:] if argv is None else argv[1:]
    if startup.BACKGROUND in args and tray.available and store.list_pages():
        log.info("started in the tray (signed in to Windows)")    # the window opens from the tray
    else:
        window.show()
        if not store.list_pages():            # first start: connect a Page before anything else
            QTimer.singleShot(400, window.open_wizard)
    try:
        return app.exec()
    finally:
        if engine.running:                    # e.g. Windows is shutting down
            engine.shutdown()
            engine.wait(30_000)
        tray.icon.hide()
        store.close()
        log.info("%s closed", APP_NAME)


if __name__ == "__main__":
    sys.exit(main())
