import customtkinter as ctk
from pytubefix import YouTube
import os
import re
import sys
import threading
import subprocess
import shutil
from tkinter import filedialog


# pytubefix runs a bundled node.exe (to pass YouTube's bot check) and we run
# ffmpeg to merge video + audio. In the windowed exe each of those would flash
# a black console window, so start every child process without one.
if sys.platform == "win32" and getattr(sys, "frozen", False):
    class _NoConsolePopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoConsolePopen


def safe_filename(title, fallback):
    """Strip only characters Windows forbids, so Hindi/other titles stay readable."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip().rstrip(".")
    return name[:80].strip() or fallback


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


def run_ffmpeg(ffmpeg_path, args):
    result = subprocess.run([ffmpeg_path, "-y", *args], capture_output=True)
    if result.returncode != 0:
        lines = result.stderr.decode(errors="replace").strip().splitlines()
        raise Exception(f"ffmpeg failed: {lines[-1] if lines else result.returncode}")


def get_ffmpeg_path():
    """Get ffmpeg path - check bundled location first, then system PATH."""
    # When running as exe, check the bundled location
    if getattr(sys, 'frozen', False):
        bundled_ffmpeg = os.path.join(sys._MEIPASS, 'ffmpeg.exe')
        if os.path.exists(bundled_ffmpeg):
            return bundled_ffmpeg

    # Fall back to system PATH
    return shutil.which('ffmpeg')


class YouTubeDownloader:
    def __init__(self):
        # UI Setup
        ctk.set_appearance_mode("dark")

        self.app = ctk.CTk()
        self.app.title("YouTube Downloader")
        self.app.geometry("600x680")
        self.app.resizable(False, False)
        self.app.configure(fg_color="#0d0d0d")

        # Download folder - default to Downloads
        self.download_path = os.path.join(os.path.expanduser("~"), "Downloads")

        # Cancel flag
        self.cancel_download = False
        self.current_temp_files = []

        self.setup_ui()

    def setup_ui(self):
        # Main container with padding
        main_frame = ctk.CTkFrame(self.app, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=30, pady=20)

        # Header section
        header_frame = ctk.CTkFrame(main_frame, fg_color="#161616", corner_radius=12)
        header_frame.pack(fill="x", pady=(0, 20))

        # App title
        title = ctk.CTkLabel(
            header_frame,
            text="YouTube Downloader",
            font=("Segoe UI", 26, "bold"),
            text_color="#ffffff"
        )
        title.pack(pady=(20, 5))

        # Subtitle
        subtitle = ctk.CTkLabel(
            header_frame,
            text="Download your favorite videos with ease",
            font=("Segoe UI", 12),
            text_color="#666666"
        )
        subtitle.pack(pady=(0, 20))

        # URL Input Section
        url_frame = ctk.CTkFrame(main_frame, fg_color="#161616", corner_radius=12)
        url_frame.pack(fill="x", pady=(0, 15))

        url_label = ctk.CTkLabel(
            url_frame,
            text="Video URL",
            font=("Segoe UI", 13, "bold"),
            text_color="#ffffff"
        )
        url_label.pack(anchor="w", padx=15, pady=(15, 5))

        self.url_entry = ctk.CTkEntry(
            url_frame,
            height=45,
            placeholder_text="Paste your YouTube link here...",
            font=("Segoe UI", 12),
            fg_color="#0d0d0d",
            border_color="#333333",
            border_width=1,
            corner_radius=8
        )
        self.url_entry.pack(fill="x", padx=15, pady=(0, 15))

        # Options Row
        options_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        options_frame.pack(fill="x", pady=(0, 15))

        # Quality Selection
        quality_frame = ctk.CTkFrame(options_frame, fg_color="#161616", corner_radius=12)
        quality_frame.pack(side="left", fill="both", expand=True, padx=(0, 8))

        quality_label = ctk.CTkLabel(
            quality_frame,
            text="Quality",
            font=("Segoe UI", 13, "bold"),
            text_color="#ffffff"
        )
        quality_label.pack(anchor="w", padx=15, pady=(12, 5))

        self.quality_var = ctk.StringVar(value="720p")
        self.quality_menu = ctk.CTkOptionMenu(
            quality_frame,
            values=["1080p", "720p", "480p", "360p", "Audio Only"],
            variable=self.quality_var,
            font=("Segoe UI", 12),
            fg_color="#22c55e",
            button_color="#16a34a",
            button_hover_color="#15803d",
            dropdown_fg_color="#161616",
            corner_radius=8,
            height=35
        )
        self.quality_menu.pack(fill="x", padx=15, pady=(0, 12))

        # Format indicator
        format_frame = ctk.CTkFrame(options_frame, fg_color="#161616", corner_radius=12)
        format_frame.pack(side="left", fill="both", expand=True, padx=(8, 0))

        format_label = ctk.CTkLabel(
            format_frame,
            text="Format",
            font=("Segoe UI", 13, "bold"),
            text_color="#ffffff"
        )
        format_label.pack(anchor="w", padx=15, pady=(12, 5))

        format_value = ctk.CTkLabel(
            format_frame,
            text="MP4 / MP3",
            font=("Segoe UI", 14),
            text_color="#22c55e",
            height=35
        )
        format_value.pack(fill="x", padx=15, pady=(0, 12))

        # Save Location
        location_frame = ctk.CTkFrame(main_frame, fg_color="#161616", corner_radius=12)
        location_frame.pack(fill="x", pady=(0, 15))

        location_header = ctk.CTkFrame(location_frame, fg_color="transparent")
        location_header.pack(fill="x", padx=15, pady=12)

        location_label = ctk.CTkLabel(
            location_header,
            text="Save Location",
            font=("Segoe UI", 13, "bold"),
            text_color="#ffffff"
        )
        location_label.pack(side="left")

        change_btn = ctk.CTkButton(
            location_header,
            text="Browse",
            width=80,
            height=30,
            font=("Segoe UI", 11),
            fg_color="#262626",
            hover_color="#333333",
            corner_radius=6,
            command=self.change_location
        )
        change_btn.pack(side="right")

        self.location_label = ctk.CTkLabel(
            location_frame,
            text=self.download_path,
            font=("Segoe UI", 11),
            text_color="#666666",
            anchor="w"
        )
        self.location_label.pack(fill="x", padx=15, pady=(0, 12))

        # Progress Section
        progress_frame = ctk.CTkFrame(main_frame, fg_color="#161616", corner_radius=12)
        progress_frame.pack(fill="x", pady=(0, 15))

        # Video Title Label
        self.title_label = ctk.CTkLabel(
            progress_frame,
            text="Ready to download",
            font=("Segoe UI", 11),
            text_color="#666666",
            wraplength=520
        )
        self.title_label.pack(padx=15, pady=(15, 8))

        # Progress Bar
        self.progress_bar = ctk.CTkProgressBar(
            progress_frame,
            height=6,
            corner_radius=3,
            fg_color="#262626",
            progress_color="#22c55e"
        )
        self.progress_bar.pack(fill="x", padx=15, pady=(0, 8))
        self.progress_bar.set(0)

        # Status Label
        self.status_label = ctk.CTkLabel(
            progress_frame,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color="#ffffff"
        )
        self.status_label.pack(pady=(0, 15))

        # Buttons Frame
        self.buttons_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        self.buttons_frame.pack(fill="x", pady=(0, 10))

        # Download Button
        self.download_btn = ctk.CTkButton(
            self.buttons_frame,
            text="Download",
            font=("Segoe UI", 16, "bold"),
            height=55,
            fg_color="#22c55e",
            hover_color="#16a34a",
            text_color="#000000",
            corner_radius=10,
            command=self.start_download_thread
        )
        self.download_btn.pack(fill="x")

        # Cancel Button (hidden by default)
        self.cancel_btn = ctk.CTkButton(
            self.buttons_frame,
            text="Cancel",
            font=("Segoe UI", 16, "bold"),
            height=55,
            fg_color="#ef4444",
            hover_color="#dc2626",
            text_color="#ffffff",
            corner_radius=10,
            command=self.cancel_download_action
        )

        # Footer with personal touch
        footer_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        footer_frame.pack(fill="x", pady=(5, 0))

        made_with_love = ctk.CTkLabel(
            footer_frame,
            text="Made with love by Kushagra for Papa",
            font=("Segoe UI", 11),
            text_color="#444444"
        )
        made_with_love.pack()

    def change_location(self):
        folder = filedialog.askdirectory(initialdir=self.download_path)
        if folder:
            self.download_path = folder
            # Truncate path if too long
            display_path = self.download_path
            if len(display_path) > 50:
                display_path = "..." + display_path[-47:]
            self.location_label.configure(text=display_path)

    def update_progress(self, stream, chunk, bytes_remaining):
        if self.cancel_download:
            raise Exception("Download cancelled")
        total_size = stream.filesize
        bytes_downloaded = total_size - bytes_remaining
        percentage = bytes_downloaded / total_size
        self.progress_bar.set(percentage)
        self.app.update()

    def start_download_thread(self):
        self.cancel_download = False
        self.current_temp_files = []
        # Run download in a separate thread to prevent UI freeze
        thread = threading.Thread(target=self.download_video)
        thread.start()

    def cancel_download_action(self):
        self.cancel_download = True
        self.status_label.configure(text="Cancelling...", text_color="#ffa500")
        self.app.update()

    def show_download_button(self):
        self.cancel_btn.pack_forget()
        self.download_btn.pack(fill="x")

    def show_cancel_button(self):
        self.download_btn.pack_forget()
        self.cancel_btn.pack(fill="x")

    def cleanup_temp_files(self):
        for f in self.current_temp_files:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except:
                pass
        self.current_temp_files = []

    def download_video(self):
        url = self.url_entry.get().strip()

        if not url:
            self.status_label.configure(text="Please enter a URL", text_color="#ef4444")
            return

        # Show cancel button
        self.show_cancel_button()
        self.progress_bar.set(0)
        self.status_label.configure(text="Connecting...", text_color="#ffd700")
        self.title_label.configure(text="Fetching video information...")
        self.app.update()

        try:
            # Create YouTube object with progress callback
            yt = YouTube(url, on_progress_callback=self.update_progress)

            if self.cancel_download:
                raise Exception("Download cancelled")

            # Show video title
            self.title_label.configure(text=yt.title, text_color="#ffffff")
            self.status_label.configure(text="Downloading...", text_color="#ffd700")
            self.app.update()

            quality = self.quality_var.get()
            ffmpeg_path = get_ffmpeg_path()
            safe_title = safe_filename(yt.title, yt.video_id)
            audio_name = f"{safe_title}_audio_temp.m4a"
            audio_path = os.path.join(self.download_path, audio_name)

            if quality == "Audio Only":
                audio_stream = pick_audio_stream(yt)
                if not audio_stream:
                    raise Exception("No audio found for this video")
                self.current_temp_files = [audio_path]
                if self.cancel_download:
                    raise Exception("Download cancelled")
                audio_stream.download(output_path=self.download_path, filename=audio_name)

                if ffmpeg_path:
                    # Real MP3 conversion (the old code only renamed the file)
                    self.status_label.configure(text="Converting to MP3...", text_color="#ffd700")
                    self.app.update()
                    final_path = os.path.join(self.download_path, f"{safe_title}.mp3")
                    run_ffmpeg(ffmpeg_path, ["-i", audio_path, "-vn", "-c:a", "libmp3lame", "-q:a", "2", final_path])
                    os.remove(audio_path)
                else:
                    final_path = os.path.join(self.download_path, f"{safe_title}.m4a")
                    os.replace(audio_path, final_path)
                self.current_temp_files = []

            elif not ffmpeg_path:
                # YouTube has stopped offering combined video+audio files for most
                # videos, so without ffmpeg to merge them we can rarely help.
                stream = yt.streams.filter(progressive=True, file_extension="mp4").order_by("resolution").desc().first()
                if not stream:
                    raise Exception("ffmpeg is missing, cannot merge video")
                if self.cancel_download:
                    raise Exception("Download cancelled")
                stream.download(output_path=self.download_path, filename=f"{safe_title}.mp4")

            else:
                # YouTube serves video and audio separately: download both, then merge.
                video_stream = pick_video_stream(yt, quality)
                audio_stream = pick_audio_stream(yt)
                if not video_stream or not audio_stream:
                    raise Exception("No downloadable streams found")

                if video_stream.resolution != quality:
                    status = f"{quality} not available, using {video_stream.resolution}..."
                    status_color = "#ffa500"
                else:
                    status = f"Downloading {quality} video..."
                    status_color = "#ffd700"
                self.status_label.configure(text=status, text_color=status_color)
                self.app.update()

                video_name = f"{safe_title}_video_temp.mp4"
                video_path = os.path.join(self.download_path, video_name)
                final_path = os.path.join(self.download_path, f"{safe_title}.mp4")
                self.current_temp_files = [video_path, audio_path]

                if self.cancel_download:
                    raise Exception("Download cancelled")
                video_stream.download(output_path=self.download_path, filename=video_name)

                if self.cancel_download:
                    raise Exception("Download cancelled")
                self.status_label.configure(text="Downloading audio...", text_color="#ffd700")
                self.app.update()
                audio_stream.download(output_path=self.download_path, filename=audio_name)

                if self.cancel_download:
                    raise Exception("Download cancelled")
                self.status_label.configure(text="Merging files...", text_color="#ffd700")
                self.app.update()

                # Both inputs are already MP4-compatible (H.264/AV1 + AAC): copy, no re-encode
                run_ffmpeg(ffmpeg_path, ["-i", video_path, "-i", audio_path, "-c", "copy", final_path])

                os.remove(video_path)
                os.remove(audio_path)
                self.current_temp_files = []

            self.progress_bar.set(1)
            self.status_label.configure(
                text="Download complete!",
                text_color="#22c55e"
            )
            self.title_label.configure(text_color="#666666")

        except Exception as e:
            error_msg = str(e)
            self.cleanup_temp_files()
            if "cancelled" in error_msg.lower():
                self.status_label.configure(text="Download cancelled", text_color="#ffa500")
                self.title_label.configure(text="Ready to download", text_color="#666666")
                self.progress_bar.set(0)
            else:
                if len(error_msg) > 40:
                    error_msg = error_msg[:40] + "..."
                self.status_label.configure(text=f"Error: {error_msg}", text_color="#ef4444")
                self.title_label.configure(text="Download failed", text_color="#666666")

        finally:
            self.show_download_button()
            self.cancel_download = False

    def run(self):
        self.app.mainloop()


def self_test(url, out_dir):
    """Headless check of the built exe (used by CI): download and merge real streams
    using the bundled node and ffmpeg. Returns log lines; raises on failure."""
    log = []
    yt = YouTube(url)
    log.append(f"title: {yt.title}")
    video = pick_video_stream(yt, "360p")
    audio = pick_audio_stream(yt)
    log.append(f"video: itag {video.itag} {video.resolution} {video.video_codec}")
    log.append(f"audio: itag {audio.itag} {audio.abr} {audio.audio_codec}")
    video_path = video.download(output_path=out_dir, filename="selftest_video.mp4")
    audio_path = audio.download(output_path=out_dir, filename="selftest_audio.m4a")
    ffmpeg_path = get_ffmpeg_path()
    log.append(f"ffmpeg: {ffmpeg_path}")
    if ffmpeg_path:
        merged = os.path.join(out_dir, "selftest_merged.mp4")
        run_ffmpeg(ffmpeg_path, ["-i", video_path, "-i", audio_path, "-c", "copy", merged])
        log.append(f"merged: {os.path.getsize(merged)} bytes")
    return log


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        # The windowed exe has no console, so results go to a log file.
        test_url, log_path = sys.argv[2], os.path.abspath(sys.argv[3])
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        try:
            lines, code = self_test(test_url, os.path.dirname(log_path)) + ["SELF-TEST PASSED"], 0
        except Exception as e:
            lines, code = [f"SELF-TEST FAILED: {type(e).__name__}: {e}"], 1
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        sys.exit(code)

    app = YouTubeDownloader()
    app.run()
