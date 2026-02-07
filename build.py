"""
Build script for Dad's YouTube Downloader
Run this on Windows to create the exe file.

Usage:
    python build.py
"""

import subprocess
import sys
import os
import urllib.request
import zipfile
import shutil


def find_customtkinter_path():
    """Find the customtkinter installation path."""
    import customtkinter
    return os.path.dirname(customtkinter.__file__)


def download_ffmpeg():
    """Download ffmpeg for Windows if not present."""
    ffmpeg_dir = os.path.join(os.path.dirname(__file__), "ffmpeg")
    ffmpeg_exe = os.path.join(ffmpeg_dir, "ffmpeg.exe")

    if os.path.exists(ffmpeg_exe):
        print("ffmpeg already downloaded.")
        return ffmpeg_exe

    print("Downloading ffmpeg (this may take a moment)...")
    os.makedirs(ffmpeg_dir, exist_ok=True)

    # Download ffmpeg essentials build
    url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    zip_path = os.path.join(ffmpeg_dir, "ffmpeg.zip")

    try:
        urllib.request.urlretrieve(url, zip_path)
        print("Extracting ffmpeg...")

        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # Find ffmpeg.exe in the archive
            for name in zip_ref.namelist():
                if name.endswith('bin/ffmpeg.exe'):
                    # Extract just ffmpeg.exe
                    with zip_ref.open(name) as source:
                        with open(ffmpeg_exe, 'wb') as target:
                            target.write(source.read())
                    break

        os.remove(zip_path)
        print(f"ffmpeg downloaded to: {ffmpeg_exe}")
        return ffmpeg_exe

    except Exception as e:
        print(f"Warning: Could not download ffmpeg: {e}")
        print("1080p downloads will fall back to 720p without ffmpeg.")
        return None


def main():
    print("=" * 50)
    print("Building YouTube Downloader for Dad")
    print("=" * 50)

    # Install/update dependencies
    print("\n[1/4] Installing dependencies...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True)

    # Download ffmpeg
    print("\n[2/4] Setting up ffmpeg...")
    ffmpeg_path = download_ffmpeg()

    # Find customtkinter path for bundling
    print("\n[3/4] Locating customtkinter...")
    ctk_path = find_customtkinter_path()
    print(f"Found customtkinter at: {ctk_path}")

    # Build with PyInstaller
    print("\n[4/4] Building executable...")

    # Determine the separator based on OS
    separator = ";" if sys.platform == "win32" else ":"

    pyinstaller_args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", "YouTubeDownloader",
        f"--add-data={ctk_path}{separator}customtkinter",
    ]

    # Add ffmpeg if downloaded
    if ffmpeg_path and os.path.exists(ffmpeg_path):
        pyinstaller_args.append(f"--add-binary={ffmpeg_path}{separator}.")

    pyinstaller_args.append("youtube_downloader.py")

    subprocess.run(pyinstaller_args, check=True)

    print("\n" + "=" * 50)
    print("Build complete!")
    print("Your executable is in the 'dist' folder:")
    print("   dist/YouTubeDownloader.exe")
    if ffmpeg_path:
        print("\nffmpeg is bundled - 1080p downloads will work!")
    print("=" * 50)

    # On Windows, keep the window open
    if sys.platform == "win32":
        input("\nPress Enter to close...")


if __name__ == "__main__":
    main()
