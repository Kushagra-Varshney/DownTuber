# Dad's Easy YouTube Downloader

A simple, user-friendly YouTube video downloader with a nice dark-themed GUI.

## Download (for Dad)

**[Download YouTubeDownloader.exe](https://github.com/Kushagra-Varshney/DownTuber/releases/latest/download/YouTubeDownloader.exe)**

This link always gives the newest version. If downloads stop working, download it again.

## Features
- 🎬 Download YouTube videos in 1080p, 720p, 480p or 360p, or just the sound as MP3
- 📋 Copy a link on YouTube and it fills itself in (or press **Paste**)
- 🖼️ Shows the video's picture, title and length before you download
- 📊 Clear progress: what it's doing, how much is done, time left, and a Cancel button
- ▶️ When it's done: **Play** or **Show in folder**, plus a sound so you know it finished
- 🕘 Last three downloads, one click to open
- 💾 Remembers your choices (Video/MP3, quality, folder) and never overwrites a file
- 💬 Plain-language messages when something goes wrong
- 🔔 One-click **Update now** when a newer version is out

## How to Use

1. Double-click `YouTubeDownloader.exe`
2. Copy a YouTube video link
3. Paste it in the app
4. Choose quality (or leave as "720p")
5. Click "Download"
6. Find the video in your Downloads folder!

## How builds work (for Kushagra)

GitHub Actions ([`.github/workflows/build.yml`](.github/workflows/build.yml)) builds the exe on Windows,
then tests it before publishing: `--self-test` checks the bundled fonts, icons, ffmpeg (merge + MP3)
and node, and `--update-test` checks the in-app updater can swap the running exe and restart.
CI can't test a real download: YouTube refuses downloads from GitHub's data-centre machines.
To check one from a home connection, run `YouTubeDownloader.exe --self-test <youtube-url> log.txt`.

- **Push to `main`**: publishes a new release. The link above always points at the latest one.
- **Push to any other branch**: updates the [`preview`](https://github.com/Kushagra-Varshney/DownTuber/releases/tag/preview) pre-release, for testing before Dad gets it.
- **Every day at 06:00 UTC**: if a newer `pytubefix` is on PyPI, rebuilds and publishes automatically.
  YouTube regularly breaks old versions, and `pytubefix` usually ships a fix within days.
- **Manually**: Actions tab → "Build Windows exe" → Run workflow.

GitHub disables scheduled workflows after 60 days without commits; re-enable from the Actions tab if that happens.

### How Dad gets updates

When the app opens it asks GitHub for the latest release. If that's newer than the version
stamped into the exe, a green **Update now** button appears in the top-right corner. Clicking it:

1. downloads the new exe next to the current one, checking its size and SHA-256 against the release;
2. renames the running exe to `.old` (Windows allows renaming a running exe, not overwriting it)
   and gives the new one its name, so desktop shortcuts keep working;
3. restarts into the new version, which deletes the `.old` file.

If anything fails, the old exe is left as it was and the browser downloads the new version
instead. Builds from branches (`preview-…`) and local runs never show the button.

### Building locally on Windows

Needs Python (3.12 is what the GitHub build uses). In this folder run `python build.py` (or double-click `build_windows.bat`).
The exe is created at `dist\YouTubeDownloader.exe`. The build downloads ffmpeg and bundles it
together with the Node.js runtime that `pytubefix` uses to pass YouTube's bot check.

## Troubleshooting

**Every video fails with an error:**
- YouTube probably changed something. Download the exe again from the link above. If the newest version
  also fails, check the Actions tab for a failed build.

**"Video unavailable" error:**
- Some videos are restricted (private, age-restricted, members-only) and can't be downloaded

**Download is slow:**
- This depends on your internet speed, not the app

**App won't open / "Windows protected your PC":**
- Click "More info" → "Run anyway"
- Make sure Windows Defender isn't blocking it
- Right-click → Properties → Unblock (if shown)
