import customtkinter as ctk
from pytubefix import YouTube
from pytubefix.cli import on_progress
import os
import sys
import threading
import subprocess
import shutil
from tkinter import filedialog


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

            if quality == "Audio Only":
                if self.cancel_download:
                    raise Exception("Download cancelled")
                # Download audio only
                stream = yt.streams.filter(only_audio=True).first()
                out_file = stream.download(output_path=self.download_path)
                self.current_temp_files.append(out_file)
                # Convert to mp3
                base, ext = os.path.splitext(out_file)
                new_file = base + '.mp3'
                if os.path.exists(new_file):
                    os.remove(new_file)
                os.rename(out_file, new_file)
                self.current_temp_files = []
            else:
                # Get video stream based on quality
                res = quality  # "1080p", "720p", "480p", or "360p"

                # First try progressive (combined video+audio) - works for 720p and below
                stream = yt.streams.filter(
                    progressive=True,
                    file_extension='mp4',
                    resolution=res
                ).first()

                if stream:
                    if self.cancel_download:
                        raise Exception("Download cancelled")
                    # Progressive stream found, download directly
                    stream.download(output_path=self.download_path)
                else:
                    # Need to download video and audio separately and merge
                    # Check if ffmpeg is available
                    ffmpeg_path = get_ffmpeg_path()
                    if not ffmpeg_path:
                        self.status_label.configure(
                            text=f"{res} needs ffmpeg, using best available...",
                            text_color="#ffa500"
                        )
                        self.app.update()
                        # Fallback to best progressive
                        stream = yt.streams.filter(
                            progressive=True,
                            file_extension='mp4'
                        ).order_by('resolution').desc().first()
                        if self.cancel_download:
                            raise Exception("Download cancelled")
                        stream.download(output_path=self.download_path)
                    else:
                        # Download video and audio separately
                        self.status_label.configure(
                            text=f"Downloading {res} video...",
                            text_color="#ffd700"
                        )
                        self.app.update()

                        # Get video stream (adaptive)
                        video_stream = yt.streams.filter(
                            adaptive=True,
                            file_extension='mp4',
                            resolution=res
                        ).first()

                        if not video_stream:
                            # Try to get highest available
                            video_stream = yt.streams.filter(
                                adaptive=True,
                                file_extension='mp4'
                            ).order_by('resolution').desc().first()
                            self.status_label.configure(
                                text=f"Using {video_stream.resolution}...",
                                text_color="#ffa500"
                            )
                            self.app.update()

                        # Get audio stream
                        audio_stream = yt.streams.filter(
                            only_audio=True,
                            file_extension='mp4'
                        ).order_by('abr').desc().first()

                        # Download both to temp files
                        safe_title = "".join(c for c in yt.title if c.isalnum() or c in (' ', '-', '_')).strip()[:50]
                        video_path = os.path.join(self.download_path, f"{safe_title}_video_temp.mp4")
                        audio_path = os.path.join(self.download_path, f"{safe_title}_audio_temp.mp4")
                        final_path = os.path.join(self.download_path, f"{safe_title}.mp4")

                        self.current_temp_files = [video_path, audio_path]

                        if self.cancel_download:
                            raise Exception("Download cancelled")

                        video_stream.download(output_path=self.download_path, filename=f"{safe_title}_video_temp.mp4")

                        if self.cancel_download:
                            raise Exception("Download cancelled")

                        self.status_label.configure(text="Downloading audio...", text_color="#ffd700")
                        self.app.update()
                        audio_stream.download(output_path=self.download_path, filename=f"{safe_title}_audio_temp.mp4")

                        if self.cancel_download:
                            raise Exception("Download cancelled")

                        self.status_label.configure(text="Merging files...", text_color="#ffd700")
                        self.app.update()

                        # Merge with ffmpeg
                        subprocess.run([
                            ffmpeg_path, '-y',
                            '-i', video_path,
                            '-i', audio_path,
                            '-c:v', 'copy',
                            '-c:a', 'aac',
                            final_path
                        ], capture_output=True)

                        # Clean up temp files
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


if __name__ == "__main__":
    app = YouTubeDownloader()
    app.run()
