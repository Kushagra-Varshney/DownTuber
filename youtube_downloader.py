"""Dad's YouTube Downloader: paste a link, pick Video or MP3, press Download."""

import contextlib
import errno
import hashlib
import io
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from tkinter import Menu, filedialog
from tkinter import font as tkfont

import customtkinter as ctk
import resvg_py
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk
from pytubefix import YouTube
from pytubefix import exceptions as yt_errors
from pytubefix import request as yt_request

try:
    from app_version import APP_VERSION  # written by the GitHub build
except ImportError:
    APP_VERSION = "dev"

REPO = "Kushagra-Varshney/DownTuber"
EXE_ASSET = "YouTubeDownloader.exe"
LATEST_EXE_URL = f"https://github.com/{REPO}/releases/latest/download/{EXE_ASSET}"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
IS_WINDOWS = sys.platform == "win32"

# Download in 2 MB pieces (default 9 MB) so the progress bar moves smoothly.
yt_request.default_range_size = 2 * 1024 * 1024

# --- Look -------------------------------------------------------------------
BG = "#111214"
SURFACE = "#1b1d21"
SURFACE_HOVER = "#26282e"
THUMB_BG = "#1f2125"
LINE = "#34373d"
TEXT = "#f4f4f5"
MUTED = "#a3a3ad"
FAINT = "#8e9099"
ACCENT = "#22c55e"
ACCENT_HOVER = "#16a34a"
ACCENT_TINT = "#15241b"
ON_ACCENT = "#0b0b0c"
UPDATE_BG = "#13241a"
UPDATE_HOVER = "#1a3324"
DANGER = "#f87171"
HEART = "#ef4444"

THUMB = (340, 191)
THUMB_PX = (680, 382)  # drawn at 2x so it stays sharp on scaled displays
THUMB_RADIUS_PX = 28

QUALITIES = ["1080p", "720p", "480p", "360p"]
MODE_LABELS = {"video": "Video", "audio": "Audio (MP3)"}
YOUTUBE_URL = re.compile(
    r"^(https?://)?([\w-]+\.)?(youtube\.com/(watch\?|shorts/|live/|embed/)|youtu\.be/)\S+$", re.I
)

# --- Fonts: DM Sans ships inside the app (assets/fonts, SIL Open Font License) --
APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(APP_DIR, "assets", "fonts")
DM_SANS = {  # weight -> (file, family name); one family per weight because Tk only knows normal/bold
    "normal": ("DMSans-Regular.ttf", "DM Sans"),
    "medium": ("DMSans-Medium.ttf", "DM Sans Medium"),
    "semibold": ("DMSans-SemiBold.ttf", "DM Sans SemiBold"),
}
# Used if DM Sans can't be loaded
FONT_FAMILIES = ({"normal": "Segoe UI", "medium": "Segoe UI Semibold", "semibold": "Segoe UI Semibold"}
                 if IS_WINDOWS else dict.fromkeys(DM_SANS, "Helvetica Neue"))
FAKE_WEIGHT = not IS_WINDOWS  # fallback fonts get medium/semibold from Tk's bold


def register_font_file(path):
    """Make a bundled .ttf usable by Tk for this process only (nothing is installed)."""
    if IS_WINDOWS:
        return ctk.FontManager.windows_load_font(path, private=True, enumerable=True)
    if sys.platform == "darwin":
        import ctypes
        import ctypes.util
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
        ct = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreText"))
        cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
        cf.CFURLCreateFromFileSystemRepresentation.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long,
                                                               ctypes.c_bool]
        ct.CTFontManagerRegisterFontsForURL.restype = ctypes.c_bool
        ct.CTFontManagerRegisterFontsForURL.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        raw = path.encode()
        url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False)
        return bool(ct.CTFontManagerRegisterFontsForURL(url, 1, None))  # 1 = this process only
    return ctk.FontManager.load_font(path)


def register_fonts():
    """Call before the window exists: Tk on macOS reads the font list once at startup."""
    for file, _ in DM_SANS.values():
        try:
            register_font_file(os.path.join(FONT_DIR, file))
        except Exception:
            pass


def use_fonts_if_loaded(root):
    """Switch the UI to DM Sans if all three weights loaded; otherwise keep the fallbacks."""
    global FAKE_WEIGHT
    available = set(tkfont.families(root))
    if all(family in available for _, family in DM_SANS.values()):
        FONT_FAMILIES.update({weight: family for weight, (_, family) in DM_SANS.items()})
        FAKE_WEIGHT = False


def font(size, weight="normal"):
    family = FONT_FAMILIES[weight]
    return (family, size, "bold") if FAKE_WEIGHT and weight != "normal" else (family, size)


def pil_font(size, weight="semibold"):
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, DM_SANS[weight][0]), size)
    except OSError:
        return ImageFont.load_default(size)


# --- Icons: Lucide SVGs (assets/icons, ISC License) -----------------------------
ICON_DIR = os.path.join(APP_DIR, "assets", "icons")


def render_svg(name, color, px):
    """Rasterise an icon at exactly px x px pixels (anti-aliased, no resampling blur)."""
    with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as f:
        svg = f.read().replace("currentColor", color)
    png = resvg_py.svg_to_bytes(svg_string=svg, width=px[0], height=px[1])
    return Image.open(io.BytesIO(png)).convert("RGBA")


class SvgIcon(ctk.CTkImage):
    """A CTkImage that re-renders its SVG at each display scaling instead of
    stretching a bitmap, so icons stay crisp at 100%, 125%, 150%... Windows scaling."""

    def __init__(self, name, color, size=16):
        self._svg_args = (name, color)
        super().__init__(self._render((size, size)), size=(size, size))

    def _render(self, px):
        try:
            return render_svg(*self._svg_args, px)
        except Exception:  # never let a missing icon stop the app
            traceback.print_exc()
            return Image.new("RGBA", px, (0, 0, 0, 0))

    def _get_scaled_light_photo_image(self, scaled_size):
        if scaled_size not in self._scaled_light_photo_images:
            self._scaled_light_photo_images[scaled_size] = ImageTk.PhotoImage(self._render(scaled_size))
        return self._scaled_light_photo_images[scaled_size]

    _get_scaled_dark_photo_image = _get_scaled_light_photo_image  # same icon in both modes


def icon(name, color, size=16):
    return SvgIcon(name, color, size)


# pytubefix runs a bundled node.exe (to pass YouTube's bot check) and we run
# ffmpeg to merge video + audio. In the windowed exe each of those would flash
# a black console window, so start every child process without one.
if IS_WINDOWS and getattr(sys, "frozen", False):
    class _NoConsolePopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoConsolePopen


# --- Small helpers ----------------------------------------------------------
def looks_like_youtube(text):
    return bool(text) and bool(YOUTUBE_URL.match(text.strip()))


def safe_filename(title, fallback):
    """Strip only characters Windows forbids, so Hindi/other titles stay readable."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip().rstrip(".")
    return name[:80].strip() or fallback


def unique_path(folder, name, ext):
    """folder/name.ext, or 'name (2).ext' etc. so nothing gets overwritten."""
    path = os.path.join(folder, name + ext)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{name} ({n}){ext}")
        n += 1
    return path


def ellipsize(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def format_size(num_bytes):
    mb = num_bytes / 1_000_000
    if mb >= 1000:
        return f"{mb / 1000:.1f} GB"
    return f"{mb:.0f} MB" if mb >= 10 else f"{mb:.1f} MB"


def format_duration(seconds):
    seconds = int(seconds or 0)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_eta(seconds):
    if seconds < 60:
        return f"{max(1, int(seconds))} s left"
    return f"{int(seconds // 60) + 1} min left"


def when_label(iso_time):
    try:
        then = datetime.fromisoformat(iso_time)
    except (TypeError, ValueError):
        return ""
    days = (datetime.now().date() - then.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return then.strftime("%A")
    return then.strftime("%d %b").lstrip("0")


def file_name(path):
    """Last part of a path, whichever slash it uses."""
    return re.split(r"[\\/]", path)[-1]


def folder_label(path):
    return os.path.basename(os.path.normpath(path)) or path


def open_path(path):
    if IS_WINDOWS:
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal_path(path):
    if IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# --- Settings (remembered between launches) ---------------------------------
def default_folder():
    return os.path.join(os.path.expanduser("~"), "Downloads")


def settings_path():
    if os.environ.get("YTD_SETTINGS_FILE"):
        return os.environ["YTD_SETTINGS_FILE"]
    base = os.environ.get("APPDATA") if IS_WINDOWS else os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base or os.path.expanduser("~"), "YouTubeDownloader", "settings.json")


def load_settings():
    settings = {"mode": "video", "quality": "720p", "folder": default_folder(), "recent": []}
    try:
        with open(settings_path(), encoding="utf-8") as f:
            saved = json.load(f)
        settings.update({k: v for k, v in saved.items() if k in settings})
    except (OSError, ValueError):
        pass
    if settings["mode"] not in MODE_LABELS:
        settings["mode"] = "video"
    if settings["quality"] not in QUALITIES:
        settings["quality"] = "720p"
    if not isinstance(settings["recent"], list):
        settings["recent"] = []
    return settings


def save_settings(settings):
    path = settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        pass


# --- Self-update (Windows exe) -----------------------------------------------
# Windows won't let a running exe be overwritten, but it does let it be renamed.
# So: download the new exe next to the old one, rename the old one to .old,
# give the new one its name, restart. The next start deletes the .old file.
# The path stays the same, so desktop shortcuts keep working, and a file the
# app downloads itself isn't flagged by "Windows protected your PC".
def can_self_update():
    return IS_WINDOWS and getattr(sys, "frozen", False)


def latest_release():
    """Newest GitHub release as {"tag", "url", "size", "sha256"}, or None."""
    request = urllib.request.Request(RELEASES_API, headers={"User-Agent": "YouTubeDownloader",
                                                            "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=8) as response:
        release = json.load(response)
    asset = next((a for a in release.get("assets", []) if a.get("name") == EXE_ASSET), None)
    if not release.get("tag_name") or not asset:
        return None
    digest = asset.get("digest") or ""
    return {"tag": release["tag_name"], "url": asset["browser_download_url"], "size": asset.get("size") or 0,
            "sha256": digest.removeprefix("sha256:") if digest.startswith("sha256:") else None}


def retry(fn, *args, attempts=20, delay=0.5):
    """Antivirus often holds a freshly written exe for a moment; wait it out."""
    for attempt in range(attempts):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def download_update(release, dest, progress=None):
    """Download the new exe to dest, checking it's complete, intact and a Windows program."""
    part = dest + ".part"
    sha256 = hashlib.sha256()
    done = 0
    request = urllib.request.Request(release["url"], headers={"User-Agent": "YouTubeDownloader"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response, open(part, "wb") as f:
            total = release["size"] or int(response.headers.get("Content-Length") or 0)
            while chunk := response.read(256 * 1024):
                f.write(chunk)
                sha256.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        with open(part, "rb") as f:
            if f.read(2) != b"MZ":
                raise ValueError("the download is not a Windows program")
        if release["size"] and done != release["size"]:
            raise ValueError("the download is incomplete")
        if release["sha256"] and sha256.hexdigest() != release["sha256"]:
            raise ValueError("the download is damaged")
        retry(os.replace, part, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise


def install_update(new_path, exe_path):
    old_path = exe_path + ".old"
    if os.path.exists(old_path):
        retry(os.remove, old_path)
    retry(os.replace, exe_path, old_path)  # allowed even while it's running
    try:
        retry(os.replace, new_path, exe_path)
    except BaseException:
        os.replace(old_path, exe_path)
        raise


def relaunch(exe_path, args=()):
    """Start a fresh, independent copy of the exe."""
    here = getattr(sys, "_MEIPASS", None)
    env = {k: v for k, v in os.environ.items() if not (here and here in v)}  # e.g. TCL_LIBRARY
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # don't reuse this copy's unpacked files
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WINDOWS else 0
    subprocess.Popen([exe_path, *args], env=env, cwd=os.path.dirname(exe_path), creationflags=flags,
                     close_fds=True)


def remove_old_update(exe_path, wait=30):
    """Delete files left by an update; the old copy can take a few seconds to exit."""
    for path in (exe_path + ".old", exe_path + ".new", exe_path + ".new.part"):
        deadline = time.monotonic() + wait
        while os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                if time.monotonic() > deadline:
                    break
                time.sleep(0.5)


# --- Downloading -------------------------------------------------------------
# YouTube clients to try, in order. YouTube flags each one separately: when it
# asks one to "confirm you're not a bot", or refuses its download links (403),
# the next often still works. Checked with pytubefix 11.4.0 (Dec 2026):
#  - VISION_OS, ANDROID_VR: fast, no player script needed; ANDROID_VR gets 403s on some music videos
#  - ANDROID_KIDS, IOS_KIDS: fast; refuse non-kids videos in <0.5 s but rescue those 403s
#  - TV_SIMPLY: works when pytubefix can decode the player script YouTube happens to send
#  - WEB/TV fail to decode; MWEB/WEB_SAFARI/IOS return empty streams without a PoToken
CLIENTS = ["VISION_OS", "ANDROID_VR", "ANDROID_KIDS", "IOS_KIDS", "TV_SIMPLY"]

# Problems with the video itself: another client won't help.
VIDEO_ERRORS = tuple(filter(None, (getattr(yt_errors, name, None) for name in (
    "VideoPrivate", "MembersOnly", "VideoRemovedByYouTubeForViolatingTOS", "VideoRemovedByUploader",
    "AccountTerminated", "VideoBlockedByCopyright", "VideoRegionBlocked", "LiveStreamError",
    "LiveStreamOffline", "LiveStreamEnded", "RecordingUnavailable",
))))


def other_client_might_work(error):
    if isinstance(error, urllib.error.HTTPError):
        return True  # e.g. 403: YouTube refused this client's download links
    # Not for problems with the video, cancelling, a missing ffmpeg, no internet or a full disk
    return not isinstance(error, VIDEO_ERRORS + (Cancelled, MissingFFmpeg, OSError))


def open_video(url, clients=CLIENTS, attempts=None):
    """A YouTube object whose stream list loaded, trying each client in turn.
    Raises the first client's error if none of them works."""
    first_error = None
    for client in clients:
        try:
            yt = YouTube(url, client=client)
            yt.fallback_clients = []  # we choose the fallbacks (pytubefix's own include broken ones)
            yt.streams  # makes the request; raises if YouTube refuses this client
            yt.chosen_client = client
            if attempts is not None:
                attempts.append(f"{client}: ok")
            return yt
        except Exception as e:
            if not other_client_might_work(e):
                raise
            if attempts is not None:
                attempts.append(f"{client}: {type(e).__name__}")
            first_error = first_error or e
    raise first_error


def download_any_client(url, yt, mode, quality, folder, progress=None, stage=None, cancelled=lambda: False,
                        attempts=None):
    """download(); if YouTube refuses this client part-way, start again with the next one."""
    client = getattr(yt, "chosen_client", None)
    later = CLIENTS[CLIENTS.index(client) + 1:] if client in CLIENTS else []
    first_error = None
    while True:
        try:
            return download(yt, mode, quality, folder, progress, stage, cancelled)
        except Exception as e:
            if not other_client_might_work(e):
                raise
            if attempts is not None:
                attempts.append(f"{getattr(yt, 'chosen_client', '?')} download: {type(e).__name__}")
            first_error = first_error or e
        if not later:
            raise first_error
        if stage:
            stage("Trying another way…")
        try:
            yt = open_video(url, later, attempts)
        except Exception as e:
            raise first_error if other_client_might_work(e) else e
        later = later[later.index(yt.chosen_client) + 1:]


class Cancelled(Exception):
    pass


class MissingFFmpeg(Exception):
    pass


def resolution_height(stream):
    match = re.match(r"(\d+)", stream.resolution or "")
    return int(match.group(1)) if match else 0


def pick_video_stream(yt, resolution):
    """Best MP4 video-only stream at (or below) the requested resolution.

    Prefers H.264 over AV1 because AV1 doesn't play on many Windows PCs
    without an extra codec.
    """
    streams = [s for s in yt.streams.filter(adaptive=True, only_video=True, file_extension="mp4") if s.resolution]
    if not streams:
        return None
    target = int(resolution.rstrip("p"))
    candidates = [s for s in streams if resolution_height(s) <= target] or streams
    best_height = max(resolution_height(s) for s in candidates)
    same_height = [s for s in candidates if resolution_height(s) == best_height]
    h264 = [s for s in same_height if (s.video_codec or "").startswith("avc1")]
    return (h264 or same_height)[0]


def pick_audio_stream(yt):
    """Highest-bitrate M4A audio, preferring the original (non-DRC, default-language) track."""
    streams = list(yt.streams.filter(only_audio=True, file_extension="mp4"))
    if not streams:
        return None

    def score(s):
        abr = int(re.sub(r"\D", "", s.abr or "") or 0)
        is_default = getattr(s, "is_default_audio_track", True) is not False
        return (is_default, not getattr(s, "is_drc", False), abr)

    return max(streams, key=score)


def get_ffmpeg_path():
    """Bundled ffmpeg when running as the exe, else whatever is on PATH."""
    if getattr(sys, "frozen", False):
        bundled = os.path.join(sys._MEIPASS, "ffmpeg.exe")
        if os.path.exists(bundled):
            return bundled
    return shutil.which("ffmpeg")


def run_ffmpeg(ffmpeg_path, args):
    result = subprocess.run([ffmpeg_path, "-y", *args], capture_output=True)
    if result.returncode != 0:
        lines = result.stderr.decode(errors="replace").strip().splitlines()
        raise Exception(f"ffmpeg failed: {lines[-1] if lines else result.returncode}")


def merge_args(video_path, audio_path):
    # Both parts are MP4-compatible already: copy, don't re-encode
    return ["-i", video_path, "-i", audio_path, "-c", "copy"]


def mp3_args(audio_path):
    return ["-i", audio_path, "-vn", "-c:a", "libmp3lame", "-q:a", "2"]


def estimate_sizes(yt):
    """{'audio': (bytes, 'MP3'), '1080p': (bytes, actual resolution), ...}"""
    audio = pick_audio_stream(yt)
    audio_size = audio.filesize if audio else 0
    sizes = {"audio": (audio_size, "MP3")}
    for quality in QUALITIES:
        video = pick_video_stream(yt, quality)
        sizes[quality] = (video.filesize + audio_size, video.resolution) if video else (audio_size, None)
    return sizes


def download(yt, mode, quality, folder, progress=None, stage=None, cancelled=lambda: False):
    """Download one video as MP4 ('video') or MP3 ('audio') into folder.

    YouTube serves video and sound separately, so videos are merged with ffmpeg.
    Pieces go to a temp folder first: a cancelled or failed download never
    leaves half-finished files in the user's folder. Returns the final path.
    progress(done_bytes, total_bytes) and stage(text) run on this thread.
    """
    stage = stage or (lambda text: None)
    ffmpeg = get_ffmpeg_path()
    audio = pick_audio_stream(yt)
    if not audio:
        raise Exception("No sound found for this video")
    video = None
    if mode == "video":
        if not ffmpeg:
            raise MissingFFmpeg()
        video = pick_video_stream(yt, quality)
        if not video:
            raise Exception("No video found for this link")

    streams = [s for s in (video, audio) if s]
    total = sum(s.filesize for s in streams)
    finished = [0]  # bytes of streams already completed

    def on_chunk(stream, chunk, bytes_remaining):
        if cancelled():
            raise Cancelled()
        if progress:
            progress(finished[0] + stream.filesize - bytes_remaining, total)

    yt.register_on_progress_callback(on_chunk)
    title = safe_filename(yt.title, yt.video_id)
    os.makedirs(folder, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="ytdl-") as tmp:
        def fetch(stream, name, label):
            if cancelled():
                raise Cancelled()
            stage(label)
            path = stream.download(output_path=tmp, filename=name)
            finished[0] += stream.filesize
            return path

        def convert(args, ext):
            final = unique_path(folder, title, ext)
            try:
                run_ffmpeg(ffmpeg, [*args, final])
            except Exception:
                if os.path.exists(final):
                    os.remove(final)
                raise
            return final

        if video:
            video_path = fetch(video, "video.mp4", "Downloading video…")
            audio_path = fetch(audio, "audio.m4a", "Downloading sound…")
            if cancelled():
                raise Cancelled()
            stage("Finishing up…")
            return convert(merge_args(video_path, audio_path), ".mp4")

        audio_path = fetch(audio, "audio.m4a", "Downloading audio…")
        if cancelled():
            raise Cancelled()
        if ffmpeg:
            stage("Converting to MP3…")
            return convert(mp3_args(audio_path), ".mp3")
        final = unique_path(folder, title, ".m4a")
        shutil.move(audio_path, final)
        return final


def friendly_error(error):
    """Turn an exception into a sentence Dad can act on."""
    messages = [
        ("VideoPrivate", "This video is private, so it can't be downloaded."),
        ("MembersOnly", "This video is only for channel members."),
        ("AgeRestrictedError", "This video is age-restricted and can't be downloaded."),
        ("AgeCheckRequiredError", "This video is age-restricted and can't be downloaded."),
        ("AgeCheckRequiredAccountError", "This video is age-restricted and can't be downloaded."),
        ("LiveStreamError", "Live streams can't be downloaded. Try again after the stream ends."),
        ("LiveStreamOffline", "This live stream hasn't started yet."),
        ("VideoRegionBlocked", "This video isn't available in your country."),
        ("BotDetection", "YouTube blocked the download. Try again later, or update the app."),
        ("PoTokenRequired", "YouTube blocked the download. Try again later, or update the app."),
        ("LoginRequired", "YouTube wants a sign-in for this video, so it can't be downloaded."),
        ("VideoUnavailable", "This video isn't available. It may have been removed."),
        ("RegexMatchError", "That doesn't look like a YouTube video link."),
        ("MaxRetriesExceeded", "The connection kept dropping. Check your internet and try again."),
    ]
    for name, message in messages:
        cls = getattr(yt_errors, name, None)
        if cls and isinstance(error, cls):
            return message
    if isinstance(error, MissingFFmpeg):
        return "Part of the app is missing (ffmpeg). Please download the app again."
    if isinstance(error, urllib.error.HTTPError) and error.code == 403:
        return "YouTube refused the download. Press Download to try again."
    if isinstance(error, (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout)):
        return "Couldn't reach YouTube. Check your internet connection."
    if isinstance(error, PermissionError):
        return "Can't save in that folder. Choose another one with Change."
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "Your disk is full. Free up some space and try again."
    return "Something went wrong: " + ellipsize(str(error) or type(error).__name__, 70)


# --- Thumbnails --------------------------------------------------------------
def rounded(image, radius):
    image = image.convert("RGBA")
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius, fill=255)
    image.putalpha(mask)
    return image


def placeholder_thumbnail():
    image = Image.new("RGBA", THUMB_PX, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, THUMB_PX[0] - 1, THUMB_PX[1] - 1), THUMB_RADIUS_PX, fill=THUMB_BG)
    cx, cy = THUMB_PX[0] // 2, THUMB_PX[1] // 2
    draw.polygon([(cx - 22, cy - 28), (cx - 22, cy + 28), (cx + 30, cy)], fill="#4b4e56")
    return image


def add_duration_badge(image, text):
    """YouTube-style length badge: translucent black, drawn into the image
    (Tk widgets can't be see-through)."""
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    badge_font = pil_font(24, "semibold")  # 12 px at 2x
    left, top, right, bottom = draw.textbbox((0, 0), text, font=badge_font)
    width, height = right - left + 20, 40
    x1, y1 = image.width - 16, image.height - 16
    x0, y0 = x1 - width, y1 - height
    draw.rounded_rectangle((x0, y0, x1, y1), 8, fill=(0, 0, 0, 190))
    draw.text((x0 + 10 - left, y0 + (height - (bottom - top)) / 2 - top), text, font=badge_font,
              fill=(255, 255, 255, 255))
    return Image.alpha_composite(image.convert("RGBA"), overlay)


def load_thumbnail(yt):
    urls = [f"https://i.ytimg.com/vi/{yt.video_id}/maxresdefault.jpg", yt.thumbnail_url]
    for url in urls:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = response.read()
            image = Image.open(io.BytesIO(data)).convert("RGB")
            # Cover-crop to 16:9 (also trims the black bars on old 4:3 thumbnails)
            return rounded(ImageOps.fit(image, THUMB_PX, Image.Resampling.LANCZOS), THUMB_RADIUS_PX)
        except Exception:
            continue
    return None


# --- UI ----------------------------------------------------------------------
class PillGroup(ctk.CTkFrame):
    """A row of selectable outlined badges (one selected)."""

    def __init__(self, master, options, value, command):
        super().__init__(master, fg_color="transparent")
        self.value = value
        self.command = command
        self.buttons = {}
        for i, option in enumerate(options):
            button = ctk.CTkButton(
                self, text=option, width=int(len(option) * 8.6 + 30), height=38, corner_radius=19,
                border_width=1, font=font(15, "medium"),
                command=lambda o=option: self.select(o, notify=True),
            )
            button.pack(side="left", padx=(0 if i == 0 else 8, 0))
            self.buttons[option] = button
        self._restyle()

    def select(self, option, notify=False):
        self.value = option
        self._restyle()
        if notify:
            self.command(option)

    def set_enabled(self, enabled):
        for button in self.buttons.values():
            button.configure(state="normal" if enabled else "disabled")

    def _restyle(self):
        # Outlined badges: the selected one in the accent colour, the rest greyed out.
        for option, button in self.buttons.items():
            if option == self.value:
                button.configure(fg_color=BG, hover_color=ACCENT_TINT, border_width=2, border_color=ACCENT,
                                 text_color=ACCENT, text_color_disabled=ACCENT_HOVER)
            else:
                button.configure(fg_color=BG, hover_color=SURFACE, border_width=1, border_color=LINE,
                                 text_color=MUTED, text_color_disabled=LINE)


class YouTubeDownloader:
    def __init__(self):
        ctk.set_appearance_mode("dark")
        register_fonts()
        self.app = ctk.CTk(fg_color=BG)
        self.app.title("YouTube Downloader")
        self.app.geometry("920x600")
        self.app.resizable(False, False)
        use_fonts_if_loaded(self.app)
        self.icons = {
            "open": icon("open", MUTED, 17),
            "play": icon("play", MUTED, 14),
            "music": icon("music", MUTED, 15),
            "check": icon("check", ACCENT, 18),
            "play_btn": icon("play", TEXT, 13),
            "folder": icon("folder", TEXT, 16),
            "download": icon("download", ON_ACCENT, 19),
            "download_off": icon("download", FAINT, 19),
            "cancel": icon("close", TEXT, 15),
            "paste": icon("paste", TEXT, 15),
            "update": icon("update", ACCENT, 13),
            "heart": icon("heart", HEART, 13),
        }

        self.settings = load_settings()
        if not os.path.isdir(self.settings["folder"]):
            self.settings["folder"] = default_folder()
        self.events = queue.Queue()     # work for the UI thread, posted by worker threads
        self.info = None                # details of the loaded video
        self.info_token = 0             # lets us ignore results of superseded loads
        self.loading_url = None
        self.pending_download = False   # Download was pressed while details were loading
        self.downloading = False
        self.cancel_flag = threading.Event()
        self.last_clipboard = None
        self.last_file = None
        self.updating = False
        self.update_release = None
        self.update_posted = 0.0
        self.debounce_job = None
        self.progress_started = 0.0
        self.progress_posted = 0.0

        self.placeholder_image = ctk.CTkImage(placeholder_thumbnail(), size=THUMB)
        self.thumb_image = None

        self.build_ui()
        self.refresh_recent()
        self.reset_preview()

        self.app.protocol("WM_DELETE_WINDOW", self.on_close)
        self.app.bind("<FocusIn>", lambda event: self.check_clipboard(), add="+")
        self.app.after(50, self.process_events)
        self.app.after(300, self.check_clipboard)
        threading.Thread(target=self.check_for_update, daemon=True).start()
        if can_self_update():
            threading.Thread(target=remove_old_update, args=(sys.executable,), daemon=True).start()

    # ----- layout -----
    def build_ui(self):
        body = ctk.CTkFrame(self.app, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=48, pady=(36, 28))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color="transparent", width=THUMB[0])
        left.grid(row=0, column=0, sticky="ns")
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(48, 0))

        # Left: preview, recent downloads, footer
        self.thumb = ctk.CTkLabel(left, text="", image=self.placeholder_image, width=THUMB[0], height=THUMB[1])
        self.thumb.pack(anchor="w")
        self.title_label = ctk.CTkLabel(left, text="", font=font(20, "semibold"), text_color=TEXT,
                                        wraplength=THUMB[0], justify="left", anchor="w")
        self.title_label.pack(anchor="w", fill="x", pady=(18, 0))
        self.meta_label = ctk.CTkLabel(left, text="", font=font(15), text_color=MUTED, anchor="w", height=22)
        self.meta_label.pack(anchor="w", fill="x", pady=(4, 0))

        left_bottom = ctk.CTkFrame(left, fg_color="transparent")
        left_bottom.pack(side="bottom", fill="x")
        self.recent_frame = ctk.CTkFrame(left_bottom, fg_color="transparent")
        ctk.CTkLabel(self.recent_frame, text="RECENT DOWNLOADS", font=font(13, "medium"),
                     text_color=MUTED, anchor="w", height=18).pack(fill="x")
        self.recent_list = ctk.CTkFrame(self.recent_frame, fg_color="transparent")
        self.recent_list.pack(fill="x")
        self.footer = ctk.CTkFrame(left_bottom, fg_color="transparent")
        self.footer.pack(fill="x")
        ctk.CTkLabel(self.footer, text="Made with", font=font(13), text_color=FAINT, height=18).pack(side="left")
        ctk.CTkLabel(self.footer, text="", image=self.icons["heart"], width=13, height=18).pack(side="left", padx=5)
        ctk.CTkLabel(self.footer, text="by KV", font=font(13), text_color=FAINT, height=18).pack(side="left")

        # Right: link, options, download
        ctk.CTkLabel(right, text="YOUTUBE LINK", font=font(13, "medium"), text_color=MUTED,
                     anchor="w", height=18).pack(fill="x")
        link_row = ctk.CTkFrame(right, fg_color="transparent")
        link_row.pack(fill="x", pady=(8, 0))
        self.paste_btn = ctk.CTkButton(link_row, text="Paste", image=self.icons["paste"], compound="left",
                                       width=96, height=38, corner_radius=9, fg_color=SURFACE,
                                       hover_color=SURFACE_HOVER, text_color=TEXT, font=font(15, "medium"),
                                       command=self.paste_from_clipboard)
        self.paste_btn.pack(side="right", pady=7)
        self.url_entry = ctk.CTkEntry(link_row, height=48, border_width=0, fg_color=BG, text_color=TEXT,
                                      font=font(17), placeholder_text="Paste a YouTube link here",
                                      placeholder_text_color=FAINT)
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.url_entry.bind("<KeyRelease>", self.on_url_typed)
        self.url_entry.bind("<Return>", lambda event: self.on_download_click())
        self.build_entry_menu()
        ctk.CTkFrame(right, height=1, corner_radius=0, fg_color=LINE).pack(fill="x")

        options = ctk.CTkFrame(right, fg_color="transparent")
        options.pack(fill="x", pady=(34, 0))
        options.grid_columnconfigure(1, weight=1)
        for row, label in enumerate(("Save as", "Quality", "Save to")):
            ctk.CTkLabel(options, text=label, font=font(15), text_color=MUTED, width=80, anchor="w").grid(
                row=row, column=0, sticky="w", pady=(0 if row == 0 else 20, 0))

        self.mode_pills = PillGroup(options, list(MODE_LABELS.values()), MODE_LABELS[self.settings["mode"]],
                                    self.on_mode_changed)
        self.mode_pills.grid(row=0, column=1, sticky="w")
        self.quality_pills = PillGroup(options, QUALITIES, self.settings["quality"], self.on_quality_changed)
        self.audio_note = ctk.CTkLabel(options, text="Best available sound, saved as MP3", font=font(15),
                                       text_color=MUTED, height=38, anchor="w")
        self.quality_slot = dict(row=1, column=1, sticky="w", pady=(20, 0))

        folder_row = ctk.CTkFrame(options, fg_color="transparent")
        folder_row.grid(row=2, column=1, sticky="ew", pady=(20, 0))
        ctk.CTkLabel(folder_row, text="", image=self.icons["folder"], width=16, height=38).pack(side="left")
        self.folder_label = ctk.CTkLabel(folder_row, text="", font=font(15, "medium"), text_color=TEXT,
                                         anchor="w", height=38)
        self.folder_label.pack(side="left", padx=(9, 0))
        self.change_btn = ctk.CTkButton(folder_row, text="Change", width=72, height=34, corner_radius=8,
                                        fg_color="transparent", hover_color=SURFACE, text_color=MUTED,
                                        font=ctk.CTkFont(family=FONT_FAMILIES["normal"], size=14, underline=True),
                                        command=self.change_folder)
        self.change_btn.pack(side="left", padx=(8, 0))
        self.show_mode_options()
        self.update_folder_label()

        bottom = ctk.CTkFrame(right, fg_color="transparent")
        bottom.pack(side="bottom", fill="x")

        self.progress_frame = ctk.CTkFrame(bottom, fg_color="transparent")
        progress_text = ctk.CTkFrame(self.progress_frame, fg_color="transparent")
        progress_text.pack(fill="x")
        self.stage_label = ctk.CTkLabel(progress_text, text="", font=font(15, "medium"), text_color=TEXT,
                                        anchor="w", height=22)
        self.stage_label.pack(side="left")
        self.stats_label = ctk.CTkLabel(progress_text, text="", font=font(14), text_color=MUTED,
                                        anchor="e", height=22)
        self.stats_label.pack(side="right")
        self.progress_bar = ctk.CTkProgressBar(self.progress_frame, height=8, corner_radius=4,
                                               fg_color=SURFACE, progress_color=ACCENT)
        self.progress_bar.pack(fill="x", pady=(12, 0))
        self.progress_bar.set(0)

        self.done_frame = ctk.CTkFrame(bottom, fg_color="transparent")
        done_text = ctk.CTkFrame(self.done_frame, fg_color="transparent")
        done_text.pack(fill="x")
        ctk.CTkLabel(done_text, text="", image=self.icons["check"], width=18, height=24).pack(side="left")
        ctk.CTkLabel(done_text, text="Saved", font=font(15, "medium"), text_color=TEXT,
                     height=24).pack(side="left", padx=(8, 10))
        self.done_name = ctk.CTkLabel(done_text, text="", font=font(14), text_color=MUTED, height=24, anchor="w")
        self.done_name.pack(side="left", fill="x", expand=True)
        done_buttons = ctk.CTkFrame(self.done_frame, fg_color="transparent")
        done_buttons.pack(fill="x", pady=(12, 0))
        ctk.CTkButton(done_buttons, text="Play", image=self.icons["play_btn"], compound="left", height=42,
                      corner_radius=10, fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                      font=font(15, "medium"), command=self.play_last).pack(side="left", fill="x", expand=True,
                                                                           padx=(0, 5))
        ctk.CTkButton(done_buttons, text="Show in folder", image=self.icons["folder"], compound="left",
                      height=42, corner_radius=10, fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                      font=font(15, "medium"), command=self.reveal_last).pack(side="left", fill="x", expand=True,
                                                                             padx=(5, 0))

        self.download_btn = ctk.CTkButton(bottom, text="Download", compound="left", height=56, corner_radius=14,
                                          font=font(17, "semibold"), command=self.on_download_click)
        self.download_btn.pack(fill="x")
        self.style_download_button(downloading=False)
        self.caption = ctk.CTkLabel(bottom, text="", font=font(14), text_color=MUTED, height=22,
                                    wraplength=410)
        self.caption.pack(fill="x", pady=(12, 0))

        self.update_btn = ctk.CTkButton(self.app, text="Update now", image=self.icons["update"],
                                        compound="left", width=128, height=30, corner_radius=15,
                                        fg_color=UPDATE_BG, hover_color=UPDATE_HOVER, text_color=ACCENT,
                                        text_color_disabled=ACCENT, font=font(13, "medium"),
                                        command=self.on_update_click)

    def build_entry_menu(self):
        menu = Menu(self.app, tearoff=0, bg=SURFACE, fg=TEXT, activebackground=SURFACE_HOVER,
                    activeforeground=TEXT, bd=0)
        menu.add_command(label="Paste", command=self.paste_from_clipboard)
        menu.add_command(label="Clear", command=lambda: self.set_url(""))

        def popup(event):
            menu.tk_popup(event.x_root, event.y_root)

        sequences = ["<Button-3>"] + (["<Button-2>", "<Control-Button-1>"] if sys.platform == "darwin" else [])
        for sequence in sequences:
            self.url_entry.bind(sequence, popup, add="+")

    # ----- worker thread -> UI thread -----
    def post(self, fn, *args):
        self.events.put((fn, args))

    def process_events(self):
        try:
            while True:
                fn, args = self.events.get_nowait()
                try:
                    fn(*args)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        finally:
            self.app.after(50, self.process_events)

    # ----- link handling -----
    def check_clipboard(self):
        """Fill in a YouTube link copied while the app was in the background."""
        if self.downloading or self.updating:
            return
        try:
            text = self.app.clipboard_get().strip()
        except Exception:
            return
        if text == self.last_clipboard:
            return
        self.last_clipboard = text
        if looks_like_youtube(text) and text != self.url_entry.get().strip():
            self.set_url(text)

    def paste_from_clipboard(self):
        try:
            text = self.app.clipboard_get().strip()
        except Exception:
            text = ""
        self.last_clipboard = text
        if looks_like_youtube(text):
            self.set_url(text)
        elif not text:
            self.show_message("Nothing is copied yet. Copy a link on YouTube first.", error=True)
        else:
            self.show_message("The copied text isn't a YouTube link.", error=True)

    def set_url(self, url):
        self.url_entry.delete(0, "end")
        if url:
            self.url_entry.insert(0, url)
            self.load_info(url)
        else:
            self.reset_preview()

    def on_url_typed(self, event=None):
        if self.debounce_job:
            self.app.after_cancel(self.debounce_job)
        self.debounce_job = self.app.after(600, self.maybe_load_typed_url)

    def maybe_load_typed_url(self):
        self.debounce_job = None
        url = self.url_entry.get().strip()
        if not url:
            self.reset_preview()
        elif looks_like_youtube(url) and url != self.loading_url and not (self.info and self.info["url"] == url):
            self.load_info(url)

    def load_info(self, url):
        self.info_token += 1
        self.loading_url = url
        self.info = None
        self.thumb.configure(image=self.placeholder_image)
        self.title_label.configure(text="Loading video…")
        self.meta_label.configure(text="")
        self.show_message("Getting video details…")
        threading.Thread(target=self._fetch_info, args=(url, self.info_token), daemon=True).start()

    def _fetch_info(self, url, token):
        try:
            yt = open_video(url)
            info = {"url": url, "yt": yt, "title": yt.title, "author": yt.author, "length": yt.length}
            info["sizes"] = estimate_sizes(yt)
            info["thumb"] = add_duration_badge(load_thumbnail(yt) or placeholder_thumbnail(),
                                               format_duration(yt.length))
            self.post(self.on_info_loaded, token, info)
        except Exception as e:
            self.post(self.on_info_failed, token, e)

    def on_info_loaded(self, token, info):
        if token != self.info_token:
            return
        self.loading_url = None
        self.info = info
        self.thumb_image = ctk.CTkImage(info["thumb"], size=THUMB)
        self.thumb.configure(image=self.thumb_image)
        self.title_label.configure(text=ellipsize(info["title"], 64))
        self.meta_label.configure(text=f"{info['author']} · {format_duration(info['length'])}")
        self.refresh_caption()
        if self.pending_download:
            self.pending_download = False
            self.start_download()

    def on_info_failed(self, token, error):
        if token != self.info_token:
            return
        self.loading_url = None
        self.pending_download = False
        self.title_label.configure(text="Couldn't load this video")
        self.meta_label.configure(text="Check the link and try again.")
        self.show_message(friendly_error(error), error=True)

    def reset_preview(self):
        self.info_token += 1
        self.info = None
        self.loading_url = None
        self.thumb.configure(image=self.placeholder_image)
        self.title_label.configure(text="Paste a YouTube link to get started")
        self.meta_label.configure(text="The video will show up here.")
        self.refresh_caption()

    # ----- options -----
    def on_mode_changed(self, label):
        self.settings["mode"] = next(k for k, v in MODE_LABELS.items() if v == label)
        save_settings(self.settings)
        self.show_mode_options()
        self.refresh_caption()

    def on_quality_changed(self, quality):
        self.settings["quality"] = quality
        save_settings(self.settings)
        self.refresh_caption()

    def show_mode_options(self):
        if self.settings["mode"] == "audio":
            self.quality_pills.grid_forget()
            self.audio_note.grid(**self.quality_slot)
        else:
            self.audio_note.grid_forget()
            self.quality_pills.grid(**self.quality_slot)

    def change_folder(self):
        folder = filedialog.askdirectory(initialdir=self.settings["folder"])
        if folder:
            self.settings["folder"] = folder
            save_settings(self.settings)
            self.update_folder_label()

    def update_folder_label(self):
        self.folder_label.configure(text=ellipsize(folder_label(self.settings["folder"]), 28))

    # ----- messages -----
    def show_message(self, text, error=False):
        self.caption.configure(text=text, text_color=DANGER if error else MUTED)

    def refresh_caption(self):
        if self.downloading:
            return
        if self.loading_url:
            self.show_message("Getting video details…")
        elif not self.info:
            self.show_message("Tip: copy a link on YouTube and it appears here by itself.")
        elif self.settings["mode"] == "audio":
            size, _ = self.info["sizes"]["audio"]
            self.show_message(f"About {format_size(size)} · MP3")
        else:
            quality = self.settings["quality"]
            size, resolution = self.info["sizes"][quality]
            if not resolution:
                self.show_message("No video available for this link. Try Audio (MP3).", error=True)
                return
            text = f"About {format_size(size)} · MP4 · {resolution}"
            if resolution != quality:
                text += " (the highest this video has)"
            self.show_message(text)

    # ----- downloading -----
    def style_download_button(self, downloading):
        if downloading:
            self.download_btn.configure(text="Cancel", image=self.icons["cancel"], fg_color=SURFACE,
                                        hover_color=SURFACE_HOVER, text_color=TEXT, state="normal")
        else:
            self.download_btn.configure(text="Download", image=self.icons["download"], fg_color=ACCENT,
                                        hover_color=ACCENT_HOVER, text_color=ON_ACCENT, state="normal")

    def set_inputs_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.url_entry.configure(state=state)
        self.paste_btn.configure(state=state)
        self.change_btn.configure(state=state)
        self.mode_pills.set_enabled(enabled)
        self.quality_pills.set_enabled(enabled)

    def on_download_click(self):
        if self.updating:
            return
        if self.downloading:
            self.cancel_flag.set()
            self.download_btn.configure(text="Cancelling…", state="disabled")
            return
        url = self.url_entry.get().strip()
        if not url:
            self.show_message("Paste a YouTube link first.", error=True)
        elif not looks_like_youtube(url):
            self.show_message("That doesn't look like a YouTube link.", error=True)
        elif self.info and self.info["url"] == url:
            self.start_download()
        else:
            self.pending_download = True
            if self.loading_url != url:
                self.load_info(url)

    def start_download(self):
        self.downloading = True
        self.cancel_flag.clear()
        self.set_inputs_enabled(False)
        self.done_frame.pack_forget()
        self.stage_label.configure(text="Starting…")
        self.stats_label.configure(text="")
        self.progress_bar.set(0)
        self.progress_frame.pack(fill="x", pady=(0, 16), before=self.download_btn)
        self.caption.configure(text="")
        self.style_download_button(downloading=True)
        self.progress_started = time.monotonic()
        args = (self.info, self.settings["mode"], self.settings["quality"], self.settings["folder"])
        threading.Thread(target=self._run_download, args=args, daemon=True).start()

    def _run_download(self, info, mode, quality, folder):
        try:
            path = download_any_client(info["url"], info["yt"], mode, quality, folder,
                                       progress=self._on_progress,
                                       stage=lambda text: self.post(self.set_stage, text),
                                       cancelled=self.cancel_flag.is_set)
            self.post(self.on_download_done, path, mode, info)
        except Cancelled:
            self.post(self.on_download_ended, "Download cancelled.", False)
        except Exception as e:
            self.post(self.on_download_ended, friendly_error(e), True)

    def _on_progress(self, done, total):
        now = time.monotonic()
        if now - self.progress_posted >= 0.1 or done >= total:
            self.progress_posted = now
            self.post(self.set_progress, done, total)

    def set_stage(self, text):
        self.stage_label.configure(text=text)

    def set_progress(self, done, total):
        if not self.downloading or not total:
            return
        fraction = min(done / total, 1.0)
        self.progress_bar.set(fraction)
        stats = f"{int(fraction * 100)}% · {format_size(done)} of {format_size(total)}"
        elapsed = time.monotonic() - self.progress_started
        if elapsed > 2 and 0 < done < total:
            stats += " · " + format_eta((total - done) / (done / elapsed))
        self.stats_label.configure(text=stats)

    def finish_download_ui(self):
        self.downloading = False
        self.progress_frame.pack_forget()
        self.set_inputs_enabled(True)
        self.style_download_button(downloading=False)

    def on_download_done(self, path, mode, info):
        self.finish_download_ui()
        self.last_file = path
        ext = os.path.splitext(path)[1].lower()
        detail = {".mp3": "MP3", ".m4a": "M4A"}.get(ext) or info["sizes"][self.settings["quality"]][1] or "MP4"
        size = os.path.getsize(path) if os.path.exists(path) else 0
        self.settings["recent"].insert(0, {"path": path, "kind": mode, "detail": detail, "size": size,
                                           "when": datetime.now().isoformat(timespec="seconds")})
        del self.settings["recent"][10:]
        save_settings(self.settings)
        self.refresh_recent()
        self.done_name.configure(text=ellipsize(os.path.basename(path), 44))
        self.done_frame.pack(fill="x", pady=(0, 16), before=self.download_btn)
        self.show_message(f"Saved in your {folder_label(os.path.dirname(path))} folder.")
        self.notify_done()

    def on_download_ended(self, message, error):
        self.finish_download_ui()
        if error:
            self.info = None  # fetch fresh details (and stream links) on the next try
        self.show_message(message, error=error)

    def notify_done(self):
        """Ping and flash the taskbar in case Dad switched to another window."""
        try:
            if IS_WINDOWS:
                import ctypes
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                ctypes.windll.user32.FlashWindow(int(self.app.wm_frame(), 16), True)
            else:
                self.app.bell()
        except Exception:
            pass

    # ----- recent downloads -----
    def refresh_recent(self):
        for child in self.recent_list.winfo_children():
            child.destroy()
        items = self.settings["recent"][:3]
        if not items:
            self.recent_frame.pack_forget()
            return
        for i, item in enumerate(items):
            row = ctk.CTkFrame(self.recent_list, fg_color="transparent")
            row.pack(fill="x", pady=(14 if i else 12, 0))
            kind_icon = self.icons["music" if item.get("kind") == "audio" else "play"]
            ctk.CTkLabel(row, text="", image=kind_icon, width=40, height=40, corner_radius=10,
                         fg_color=SURFACE).pack(side="left")
            open_btn = ctk.CTkButton(row, text="", image=self.icons["open"], width=36, height=36, corner_radius=9,
                                     fg_color="transparent", hover_color=SURFACE,
                                     command=lambda p=item.get("path", ""): self.open_recent(p))
            open_btn.pack(side="right")
            text = ctk.CTkFrame(row, fg_color="transparent")
            text.pack(side="left", fill="x", expand=True, padx=(12, 8))
            name = os.path.splitext(file_name(item.get("path", "")))[0]
            meta = " · ".join(x for x in (item.get("detail", ""), format_size(item.get("size", 0)),
                                          when_label(item.get("when"))) if x)
            ctk.CTkLabel(text, text=ellipsize(name, 32), font=font(14, "medium"), text_color=TEXT,
                         anchor="w", height=20).pack(fill="x")
            ctk.CTkLabel(text, text=meta, font=font(13), text_color=MUTED, anchor="w", height=18).pack(fill="x")
        self.recent_frame.pack(fill="x", pady=(0, 22), before=self.footer)

    def open_recent(self, path):
        if os.path.exists(path):
            open_path(path)
        else:
            self.show_message("That file was moved or deleted.", error=True)

    def play_last(self):
        self.open_recent(self.last_file or "")

    def reveal_last(self):
        if self.last_file and os.path.exists(self.last_file):
            reveal_path(self.last_file)
        else:
            self.show_message("That file was moved or deleted.", error=True)

    # ----- updates -----
    def check_for_update(self):
        if not APP_VERSION.startswith("v"):  # dev and preview builds don't nag
            return
        try:
            release = latest_release()
        except Exception:
            return
        if release and release["tag"] != APP_VERSION:
            self.post(self.show_update_button, release)

    def show_update_button(self, release):
        self.update_release = release
        self.update_btn.place(relx=1.0, x=-20, y=8, anchor="ne")

    def on_update_click(self):
        if self.updating:
            return
        if not can_self_update():
            self.update_in_browser()
            return
        if self.downloading:
            self.show_message("Let the download finish, then press Update now.", error=True)
            return
        self.updating = True
        self.set_inputs_enabled(False)
        self.download_btn.configure(state="disabled", fg_color=SURFACE, text_color_disabled=FAINT,
                                    image=self.icons["download_off"])
        self.update_btn.configure(text="Updating…", state="disabled")
        self.show_message("Getting the new version. This takes a minute…")
        threading.Thread(target=self._run_update, args=(self.update_release,), daemon=True).start()

    def _run_update(self, release):
        exe = sys.executable
        new = exe + ".new"
        try:
            download_update(release, new, progress=self._on_update_progress)
            install_update(new, exe)
        except Exception:
            traceback.print_exc()
            with contextlib.suppress(OSError):
                os.remove(new)
            self.post(self.on_update_failed)
            return
        self.post(self.on_update_installed)

    def _on_update_progress(self, done, total):
        now = time.monotonic()
        if total and (now - self.update_posted >= 0.2 or done >= total):
            self.update_posted = now
            self.post(lambda: self.update_btn.configure(text=f"Updating… {int(done * 100 / total)}%"))

    def on_update_installed(self):
        self.show_message("Updated! Opening the new version…")
        self.update_btn.configure(text="Restarting…")

        def restart():
            try:
                relaunch(sys.executable)
            except Exception:
                traceback.print_exc()
                self.show_message("Updated! Close this window and open the app again.")
                return
            self.app.destroy()

        self.app.after(900, restart)

    def on_update_failed(self):
        self.updating = False
        self.set_inputs_enabled(True)
        self.style_download_button(downloading=False)
        self.update_btn.configure(text="Update now", state="normal")
        self.update_in_browser(failed=True)

    def update_in_browser(self, failed=False):
        webbrowser.open(LATEST_EXE_URL)
        lead = "Couldn't update by itself, so the new version" if failed else "The new version"
        self.show_message(f"{lead} is downloading in your browser. Open it from your Downloads folder, "
                          "then close this window.", error=failed)

    def on_close(self):
        self.cancel_flag.set()
        self.app.destroy()

    def run(self):
        self.app.mainloop()


def check_bundle(log):
    """Checks that need no YouTube: everything the exe ships with is there and works.
    (YouTube refuses downloads from data-centre machines like GitHub's, so CI runs only this.)"""
    log.append(f"version: {APP_VERSION}")
    icons = sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))
    for name in icons:
        if render_svg(name, ACCENT, (32, 32)).getbbox() is None:
            raise RuntimeError(f"icon {name} rendered blank")
    log.append(f"icons: {len(icons)} rendered")
    missing_fonts = [f for f, _ in DM_SANS.values() if not os.path.exists(os.path.join(FONT_DIR, f))]
    if missing_fonts:
        raise RuntimeError(f"fonts missing: {missing_fonts}")
    log.append("fonts: DM Sans present")

    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise MissingFFmpeg()
    with tempfile.TemporaryDirectory(prefix="ytdl-check-") as tmp:
        video, audio = os.path.join(tmp, "video.mp4"), os.path.join(tmp, "audio.m4a")
        run_ffmpeg(ffmpeg, ["-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", "-c:v", "mpeg4", video])
        run_ffmpeg(ffmpeg, ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", audio])
        for args, name in ((merge_args(video, audio), "merged.mp4"), (mp3_args(audio), "sound.mp3")):
            out = os.path.join(tmp, name)
            run_ffmpeg(ffmpeg, [*args, out])
            if os.path.getsize(out) < 1000:
                raise RuntimeError(f"ffmpeg made an empty {name}")
    log.append(f"ffmpeg: merges MP4 and converts MP3 ({ffmpeg})")

    # The bundled node decodes YouTube's stream signatures through pytubefix's runner
    from pytubefix.sig_nsig.node_runner import NodeRunner
    runner = NodeRunner("var _yt_player={};(function(g){var add1=function(x){return x+1};})(_yt_player);")
    try:
        runner.load_function("add1")
        result = runner.call([41])
    finally:
        runner.close()
    if result != 42:
        raise RuntimeError(f"node runner returned {result!r}")
    log.append(f"node: runs pytubefix's script runner ({NodeRunner._node_path()})")


def self_test(url, out_dir, log):
    """check_bundle(), then (if url is given) a real MP4 + MP3 download through the
    same code the app uses. Run that part from a home connection. Raises on failure."""
    check_bundle(log)
    if not url:
        return
    attempts = []
    try:
        yt = open_video(url, attempts=attempts)
    finally:
        log.append("clients: " + ", ".join(attempts))
    log.append(f"title: {yt.title}")
    for mode in ("video", "audio"):
        attempts = []
        try:
            path = download_any_client(url, yt, mode, "360p", out_dir, attempts=attempts)
        finally:
            if attempts:
                log.append(f"{mode} retries: " + ", ".join(attempts))
        log.append(f"{mode}: {os.path.basename(path)} ({os.path.getsize(path)} bytes)")


def update_test(stage, log_path):
    """CI check of the exe swap + restart, run on real Windows. Before starting it,
    CI puts a copy of the exe next to it named <exe>.new."""
    exe = sys.executable

    def log(line):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    try:
        if stage == "--update-test":
            install_update(exe + ".new", exe)
            log("swapped: running exe renamed to .old, new exe in its place")
            relaunch(exe, ["--update-test-relaunched", log_path])
            log("relaunched the new exe")
            return 0
        log("new exe started")
        remove_old_update(exe, wait=60)
        left = [os.path.basename(p) for p in (exe + ".old", exe + ".new") if os.path.exists(p)]
        if left or not os.path.exists(exe):
            raise RuntimeError(f"files left behind: {left}")
        log("old exe cleaned up")
        log("UPDATE-TEST PASSED")
        return 0
    except Exception as e:
        log(f"UPDATE-TEST FAILED: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("--update-test", "--update-test-relaunched"):
        sys.exit(update_test(sys.argv[1], os.path.abspath(sys.argv[2])))
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--self-test":
        # --self-test [url] log   (the windowed exe has no console, so results go to a log file)
        test_url = sys.argv[2] if len(sys.argv) == 4 else None
        log_path = os.path.abspath(sys.argv[-1])
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        lines = []
        try:
            self_test(test_url, os.path.dirname(log_path), lines)
            lines, code = lines + ["SELF-TEST PASSED"], 0
        except Exception as e:
            lines, code = lines + [f"SELF-TEST FAILED: {type(e).__name__}: {e}"], 1
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        sys.exit(code)

    YouTubeDownloader().run()
