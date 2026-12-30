# PyInstaller recipe for the standalone SalahWidget-Windows.exe. Use build.bat.
a = Analysis(
    ["salah_widget_app.pyw"],
    datas=[("salah_ui/fonts", "salah_ui/fonts"), ("salah_ui/sounds", "salah_ui/sounds")],
    excludes=["tkinter", "unittest", "pydoc", "doctest", "test", "lib2to3", "sqlite3", "asyncio",
              "multiprocessing", "concurrent", "xml", "pdb"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, a.binaries, a.datas,
    name="SalahWidget-Windows",
    icon="app_icon.ico",
    version="version_info.txt",
    console=False,
    upx=False,  # packed programs trip antivirus heuristics
)
