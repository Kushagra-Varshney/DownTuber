@echo off
echo ========================================
echo Building Dad's YouTube Downloader
echo ========================================

REM Install dependencies
echo Installing dependencies...
pip install -r requirements.txt

REM Build the exe
echo Building executable...
pyinstaller --noconfirm --onefile --windowed ^
    --name "DadsYouTubeDownloader" ^
    --add-data "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python*\Lib\site-packages\customtkinter;customtkinter" ^
    youtube_downloader.py

echo ========================================
echo Build complete!
echo Your exe is in the 'dist' folder
echo ========================================
pause
