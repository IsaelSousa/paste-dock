from pathlib import Path
import shutil
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parent
    windows = sys.platform == "win32"
    platform = "Windows" if windows else "Linux"
    dist = root / "dist"
    output = dist / platform.lower()
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
            "--distpath", str(output),
            "--workpath", str(root / "build" / platform.lower()),
            "--specpath", str(root),
            "--name", "PasteDock", "--add-data", "assets:assets", "--add-data", "LICENSE:.", "app.py",
        ],
        cwd=root,
        check=True,
    )
    archive = shutil.make_archive(
        str(dist / f"PasteDock-{platform}"),
        "zip" if windows else "gztar",
        root_dir=output,
        base_dir="PasteDock",
    )
    print(archive)


if __name__ == "__main__":
    main()
