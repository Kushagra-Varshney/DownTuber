# Dad's Easy YouTube Downloader

A simple, user-friendly YouTube video downloader with a nice dark-themed GUI.

## Features
- 🎬 Download YouTube videos in different qualities
- 🎵 Extract audio as MP3
- 📊 Progress bar showing download status
- 📁 Choose download location
- 🌙 Clean dark theme

## How to Use (For Dad)

1. Double-click `DadsYouTubeDownloader.exe`
2. Copy a YouTube video link
3. Paste it in the app
4. Choose quality (or leave as "Highest Quality")
5. Click "Download Video"
6. Find the video in your Downloads folder!

## Building the EXE (For Kushagra)

### On Windows:

1. Make sure Python 3.8+ is installed
2. Open Command Prompt in this folder
3. Run:
   ```
   python build.py
   ```
4. The exe will be created in the `dist` folder

### Alternative method:
Just double-click `build_windows.bat`

## Requirements
- Python 3.8+
- Windows 10/11

## Troubleshooting

**"Video unavailable" error:**
- Some videos are restricted and can't be downloaded

**Download is slow:**
- This depends on your internet speed, not the app

**App won't open:**
- Make sure Windows Defender isn't blocking it
- Right-click → Properties → Unblock (if shown)
