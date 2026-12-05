"""
Build script for Dad's YouTube Downloader.
Run this on Windows to create the exe file (GitHub Actions runs it too).

Usage:
    python build.py
"""

import os
import subprocess
import sys
import urllib.request
import zipfile

IS_WINDOWS = sys.platform == "win32"
HERE = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "YouTubeDownloader"

# Tried in order. Both zips contain .../bin/ffmpeg.exe (with MP3 support).
FFMPEG_URLS = [
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
]


def find_package_dir(name):
    module = __import__(name)
    return os.path.dirname(module.__file__)


def download_ffmpeg():
    """Download ffmpeg.exe (Windows) if not present. Returns its path or None."""
    ffmpeg_dir = os.path.join(HERE, "ffmpeg")
    ffmpeg_exe = os.path.join(ffmpeg_dir, "ffmpeg.exe")

    if os.path.exists(ffmpeg_exe):
        print("ffmpeg already downloaded.")
        return ffmpeg_exe

    os.makedirs(ffmpeg_dir, exist_ok=True)
    zip_path = os.path.join(ffmpeg_dir, "ffmpeg.zip")

    for url in FFMPEG_URLS:
        print(f"Downloading ffmpeg from {url} ...")
        try:
            urllib.request.urlretrieve(url, zip_path)
            with zipfile.ZipFile(zip_path) as archive:
                member = next(n for n in archive.namelist() if n.endswith("bin/ffmpeg.exe"))
                with archive.open(member) as source, open(ffmpeg_exe, "wb") as target:
                    target.write(source.read())
            print(f"ffmpeg downloaded to: {ffmpeg_exe}")
            return ffmpeg_exe
        except Exception as e:
            print(f"  failed: {e}")
        finally:
            if os.path.exists(zip_path):
                os.remove(zip_path)

    return None


def node_binary():
    """The Node.js binary pytubefix uses to pass YouTube's bot check.

    pytubefix looks for it inside the nodejs_wheel package folder, so it must
    be bundled at the same relative path.
    """
    node_dir = find_package_dir("nodejs_wheel")
    if IS_WINDOWS:
        return os.path.join(node_dir, "node.exe"), "nodejs_wheel"
    return os.path.join(node_dir, "bin", "node"), os.path.join("nodejs_wheel", "bin")


def verify_bundle(exe_path, ffmpeg_bundled):
    """Fail the build if files the app needs at runtime are missing from the exe."""
    from PyInstaller.archive.readers import CArchiveReader

    names = {name.replace("\\", "/") for name in CArchiveReader(exe_path).toc}
    required = [
        "nodejs_wheel/node.exe" if IS_WINDOWS else "nodejs_wheel/bin/node",
        "pytubefix/botGuard/vm/botGuard.js",
        "pytubefix/sig_nsig/vm/runner.js",
        "assets/fonts/DMSans-Regular.ttf",
        "assets/fonts/DMSans-Medium.ttf",
        "assets/fonts/DMSans-SemiBold.ttf",
        "assets/icons/open.svg",
    ]
    if ffmpeg_bundled:
        required.append("ffmpeg.exe")
    missing = [r for r in required if r not in names]
    if missing:
        sys.exit(f"Build is missing required files: {missing}")
    print("Bundle check passed:", ", ".join(required))


def main():
    print("=" * 50)
    print("Building YouTube Downloader for Dad")
    print("=" * 50)

    print("\n[1/4] Installing dependencies...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", os.path.join(HERE, "requirements.txt")], check=True)

    print("\n[2/4] Setting up ffmpeg...")
    ffmpeg_path = download_ffmpeg() if IS_WINDOWS else None
    if IS_WINDOWS and not ffmpeg_path:
        # YouTube now serves video and audio separately, so without ffmpeg
        # to merge them the app can't download videos at all.
        sys.exit("Could not download ffmpeg; refusing to build an exe that can't download videos.")

    print("\n[3/4] Locating packages...")
    sep = ";" if IS_WINDOWS else ":"
    ctk_path = find_package_dir("customtkinter")
    node_path, node_dest = node_binary()
    if not os.path.exists(node_path):
        sys.exit(f"Node.js binary not found at {node_path} (is pytubefix >= 11 installed?)")
    print(f"customtkinter: {ctk_path}")
    print(f"node:          {node_path}")

    print("\n[4/4] Building executable...")
    pyinstaller_args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", APP_NAME,
        f"--add-data={ctk_path}{sep}customtkinter",
        "--collect-data=pytubefix",  # botGuard.js / runner.js
        f"--add-binary={node_path}{sep}{node_dest}",
        f"--add-data={os.path.join(HERE, 'assets')}{sep}assets",  # DM Sans fonts + Lucide icons
    ]
    if ffmpeg_path:
        pyinstaller_args.append(f"--add-binary={ffmpeg_path}{sep}.")
    pyinstaller_args.append(os.path.join(HERE, "youtube_downloader.py"))

    subprocess.run(pyinstaller_args, check=True, cwd=HERE)

    exe_path = os.path.join(HERE, "dist", APP_NAME + (".exe" if IS_WINDOWS else ""))
    verify_bundle(exe_path, ffmpeg_bundled=bool(ffmpeg_path))

    print("\n" + "=" * 50)
    print("Build complete!")
    print(f"Your executable is at: {exe_path}")
    print("=" * 50)

    # When double-clicked on Windows, keep the window open (not in CI)
    if IS_WINDOWS and not os.environ.get("CI"):
        input("\nPress Enter to close...")


if __name__ == "__main__":
    main()
