# PyInstaller recipe for ITPostsForYou.exe (one folder, no console window).
#   pyinstaller packaging/itposts.spec --noconfirm      (packaging/build.ps1 does this on Windows)
# The result is dist/ITPostsForYou/, which installer.iss turns into the Setup.exe.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

HERE = Path(SPECPATH)                       # noqa: F821 - set by PyInstaller
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
from itposts import APP_NAME, __version__  # noqa: E402

datas = collect_data_files("itposts")                      # the app icon
datas += collect_data_files("imageio_ffmpeg", subdir="binaries")   # ffmpeg itself
datas += copy_metadata("keyring")                         # keyring reads its own version
notices = ROOT / "build" / "THIRD-PARTY-NOTICES.txt"        # made by packaging/notices.py
if notices.exists():
    datas.append((str(notices), "."))
binaries = collect_dynamic_libs("pi_heif")

# Qt parts the app doesn't use (smaller download)
UNUSED_QT = ["QtQml", "QtQuick", "QtQuickWidgets", "QtQuick3D", "QtPdf", "QtPdfWidgets", "QtSql",
             "QtTest", "QtDesigner", "QtHelp", "QtUiTools", "QtOpenGL", "QtOpenGLWidgets",
             "QtConcurrent", "QtXml", "QtDBus", "QtPrintSupport"]

a = Analysis(                                                 # noqa: F821
    [str(HERE / "launch.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["keyring.backends.Windows", "pi_heif"],
    excludes=["tkinter", "pytest", "pytestqt", "ruff", "pillow_heif", "numpy", "yaml", "cryptography", "gi", "IPython"] + [f"PySide6.{m}" for m in UNUSED_QT],
    noarchive=False,
)
pyz = PYZ(a.pure)                                              # noqa: F821

version_info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
    )

    nums = tuple(int(x) for x in __version__.split(".")[:3]) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", APP_NAME), StringStruct("FileDescription", APP_NAME),
            StringStruct("FileVersion", __version__), StringStruct("ProductName", APP_NAME),
            StringStruct("ProductVersion", __version__), StringStruct("OriginalFilename", "ITPostsForYou.exe"),
        ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
    )

exe = EXE(                                                     # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ITPostsForYou",
    icon=str(ROOT / "src" / "itposts" / "app" / "assets" / "icon.ico"),
    version=version_info,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ITPostsForYou", upx=False)  # noqa: F821
