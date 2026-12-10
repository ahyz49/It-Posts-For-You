"""Starts the desktop app:  py -m itposts.app   (the installed ITPostsForYou.exe runs the same).

Options (besides ``--background``, used when Windows starts it at sign-in):
  --self-test [--report FILE]   check that everything the app needs works, then exit (0 = all fine)
  --quit                        close a running copy (the installer, before an update or uninstall)
  --forget-secrets              delete the saved Facebook connection from Credential Manager
                                (the uninstaller, when you choose to remove everything)
  --start-with-windows on|off   save that setting and update the sign-in entry (the installer)
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from itposts import APP_NAME, __version__, paths, startup
from itposts.app.activity import open_folder
from itposts.app.engine import PostingEngine
from itposts.app.errors import crash_message, install_crash_handler, plain_error
from itposts.app.single import (
    SingleInstance,
    ask_running_copy_to_quit,
    ask_running_copy_to_show,
    hold_mutex,
    server_name,
)
from itposts.app.tray import Tray
from itposts.app.updater import UpdateWatcher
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


def forget_secrets() -> int:
    """Delete the App Secret and every Page's token from Credential Manager."""
    vault = Vault()
    store = open_db(paths.db_path()) if paths.db_path().exists() else None
    try:
        pages = store.list_pages() if store else []
        for page in pages:
            vault.delete_page_token(page.fb_page_id)
        vault.delete_app_secret()
    except Exception:  # noqa: BLE001 - nothing saved, or no Credential Manager: nothing to forget
        return 1
    finally:
        if store is not None:
            store.close()
    return 0


def set_start_with_windows(on: bool) -> int:
    settings = paths.Settings.load()
    settings.start_with_windows = on
    settings.save()
    try:
        startup.set_enabled(on)
    except OSError:
        return 1
    return 0


def _option(args: list[str], name: str) -> str | None:
    if name in args and args.index(name) + 1 < len(args):
        return args[args.index(name) + 1]
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = argv[1:]
    if "--self-test" in args:
        from itposts.app import selftest

        report = _option(args, "--report")
        return selftest.run(Path(report) if report else None)
    if "--forget-secrets" in args:
        return forget_secrets()
    if "--start-with-windows" in args:
        return set_start_with_windows(_option(args, "--start-with-windows") != "off")
    app = QApplication.instance() or QApplication(argv)
    if "--quit" in args:
        return 0 if ask_running_copy_to_quit(server_name()) else 1
    try:
        return _run(app, args)
    except Exception as e:  # noqa: BLE001 - the app couldn't start: say so instead of vanishing
        get_logger().exception("%s couldn't start", APP_NAME)
        show_problem(f"{APP_NAME} couldn't start. {plain_error(e)}", "Couldn't start")
        return 1


def _run(app: QApplication, args: list[str]) -> int:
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

    hold_mutex()
    store = open_db(paths.db_path())
    single = SingleInstance(name, app)
    window = MainWindow(store)
    single.show_requested.connect(window.bring_to_front)

    vault = Vault()
    engine = PostingEngine(paths.db_path(), lambda s: build_scheduler(s, vault), paths.run_lock_path())
    window.attach_engine(engine)
    app.setQuitOnLastWindowClosed(False)      # closing the window leaves posting running in the tray
    tray = Tray(window, engine, quit_app=app.quit)
    single.quit_requested.connect(tray.quit)            # the installer is updating or removing the app
    watcher = UpdateWatcher(store, parent=app)
    window.attach_updates(watcher)
    watcher.announce.connect(tray.show_update)
    watcher.start()
    engine.start()
    startup.sync(paths.Settings.load().start_with_windows)   # keeps the sign-in entry up to date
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
