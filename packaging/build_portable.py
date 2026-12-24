"""做出可以直接发给别人的文件夹：官方签名的 Python、本软件的代码和用到的组件。

里面没有自制的 exe。自制的 exe 没有数字签名，常被杀毒软件误当成病毒删掉。
在 Windows 上用要一起打包的那个 Python 运行，它必须是 python.org 的官方版本。
"""
import compileall
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "ChoirSinger"
UNUSED = ("test", "site-packages", "idlelib", "turtledemo", "ensurepip", "venv", "lib2to3", "pydoc_data", "__pycache__")


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    base, python, app = Path(sys.base_prefix), OUT / "python", OUT / "app"
    python.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "LICENSE.txt", *(f.name for f in base.glob("*.dll"))):
        shutil.copy2(base / name, python)
    shutil.copytree(base / "DLLs", python / "DLLs", ignore=shutil.ignore_patterns("_test*", "*.ico", "*.cat"))
    shutil.copytree(base / "Lib", python / "Lib", ignore=shutil.ignore_patterns(*UNUSED))
    shutil.copytree(base / "tcl", python / "tcl", ignore=shutil.ignore_patterns("*.lib", "*.sh", "demos", "nmake"))
    # 有这个文件，Python 就只在这几个文件夹里找组件，不受别人电脑里其他 Python 的影响
    version = "python{}{}".format(*sys.version_info[:2])
    (python / f"{version}._pth").write_text("Lib\nDLLs\n..\\app\n..\\app\\lib\n", "utf-8")

    app.mkdir()
    shutil.copy(ROOT / "main.py", app)
    shutil.copytree(ROOT / "choir_singer", app / "choir_singer", ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-compile", "--only-binary=:all:",
                    "-r", str(ROOT / "requirements.txt"), "-t", str(app / "lib")], check=True)
    shutil.rmtree(app / "lib" / "bin", ignore_errors=True)
    for tests in [p for p in (app / "lib").rglob("tests") if p.is_dir()]:
        shutil.rmtree(tests)
    # 先编译好，头一次打开就不用等。解压会改变文件时间，所以不按时间检查
    for folder in (python / "Lib", app):
        compileall.compile_dir(folder, quiet=2, invalidation_mode=compileall.py_compile.PycInvalidationMode.UNCHECKED_HASH,
                               stripdir=str(OUT))

    shutil.copy(ROOT / "packaging" / "start.bat", OUT)
    shutil.copy(ROOT / "README.md", OUT)
    shutil.copy(ROOT / "README.en.md", OUT)
    shutil.copy(ROOT / "LICENSE", OUT / "LICENSE.txt")
    shutil.copytree(ROOT / "examples", OUT / "examples")
    files = [f for f in OUT.rglob("*") if f.is_file()]
    print(f"{OUT}: {len(files)} files, {sum(f.stat().st_size for f in files) / 2 ** 20:.0f} MB")


if __name__ == "__main__":
    main()
