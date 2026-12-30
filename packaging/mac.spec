# 苹果电脑版（M 系列芯片）：pyinstaller packaging/mac.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "choir_singer" / "data"), "choir_singer/data"), (str(ROOT / "LICENSE"), "."), (str(ROOT / "examples"), "examples")]
datas += collect_data_files("pypinyin") + collect_data_files("certifi")
binaries, hidden = [], []
for name in ("customtkinter", "tkinterdnd2", "onnxruntime", "soundfile", "sounddevice", "tinysoundfont", "verovio", "resvg_py", "skia"):
    d, b, h = collect_all(name)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h

a = Analysis([str(ROOT / "main.py")], pathex=[str(ROOT)], datas=datas, binaries=binaries, hiddenimports=hidden)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="ChoirSinger", console=False)
app = BUNDLE(COLLECT(exe, a.binaries, a.datas, name="ChoirSinger"), name="ChoirSinger.app", icon=str(ROOT / "choir_singer/data/icon.ico"),
             bundle_identifier="io.github.xinxinbawoody-hue.choir-singer", version="0.4.0", info_plist={
    "NSHighResolutionCapable": True,
    "NSMicrophoneUsageDescription": "跟唱打分的时候，用麦克风听你唱得准不准。声音不会录下来。 / Used to check your pitch when you sing along. Nothing is recorded.",
    "LSAppNapIsDisabled": True,              # 窗口被挡住时也要接着唱，不要为了省电停下来
    "LSMinimumSystemVersion": "14.0",
    "CFBundleDevelopmentRegion": "en",
    "CFBundleLocalizations": ["en", "zh_CN"],              # 系统自己的窗口（存储、打开）跟着电脑的语言
    "CFBundleDocumentTypes": [
        {"CFBundleTypeName": "Choir Singer", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Owner", "CFBundleTypeExtensions": ["choir"]},
        {"CFBundleTypeName": "Score", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
         "CFBundleTypeExtensions": ["musicxml", "mxl", "mscz", "mscx", "xml"]}],
})
