"""Build the Windows single-file exe with PyInstaller.

    pip install -r requirements.txt -r requirements-build.txt
    python build_exe.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "A3试卷拆分"


def main():
    dist = os.path.join(ROOT, "dist")
    work = os.path.join(ROOT, "build", "pyinstaller")
    spec = os.path.join(ROOT, "build", "spec")
    os.makedirs(dist, exist_ok=True)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--onefile", "--windowed",
        "--name", NAME,
        "--distpath", dist,
        "--workpath", work,
        "--specpath", spec,
        os.path.join(ROOT, "split_a3_app.py"),
    ]
    print("running:", " ".join(cmd))
    rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        sys.exit(f"PyInstaller failed with code {rc}")
    out = os.path.join(dist, NAME + ".exe")
    print(f"built {out} ({os.path.getsize(out)} bytes)")


if __name__ == "__main__":
    main()
