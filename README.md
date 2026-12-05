# VDWall

A lightweight live-wallpaper app for Windows 10/11 with one feature most wallpaper apps lack:
**a different live wallpaper on every virtual desktop.**

Desktop 1 can play a rainy-city loop, Desktop 2 a space video, Desktop 3 a GIF, and the wallpaper
switches automatically when you switch desktops.

## Features

- Different video / GIF / image wallpaper per virtual desktop (plus a "Default" for the rest)
- Multi-monitor: one wallpaper for all monitors, or a different one per monitor
- Formats: mp4, mkv, webm, avi, mov, wmv, gif, png, jpg, bmp, webp
- Scaling: Fill, Fit, Stretch; volume, mute, playback speed
- Auto-pause when an app is fullscreen or maximized on that monitor; resumes on minimize/restore
- Game mode: fullscreen D3D games (or any .exe you list) unload the wallpaper completely
- Pause on battery
- System tray icon, start with Windows, single instance
- Settings are stored in `%APPDATA%\VDWall\config.json`

## Install

Download `VDWall_Setup.exe` from the [Releases](../../releases) page and run it.
(It is not code-signed, so Windows SmartScreen or your antivirus may warn you. You can
review the source here and build it yourself, see below.)

## Run from source

Requires 64-bit Python 3.9+ on Windows.

```
pip install -r requirements.txt
python vdwall.py
```

## Build the .exe and installer yourself

1. Install [Inno Setup 6](https://jrsoftware.org/isdl.php) (free).
2. Double-click `build_exe.bat`.

Output: `dist\VDWall\VDWall.exe` and `installer_output\VDWall_Setup.exe`.

## How it works

1. Sends the undocumented `0x052C` message to `Progman` so Explorer creates a `WorkerW` window behind the desktop icons.
2. Creates one Qt window per monitor and parents it to that `WorkerW`.
3. Polls the registry (`HKCU\...\Explorer\VirtualDesktops` and `SessionInfo\<n>\VirtualDesktops`) to know which
   virtual desktop is active and swaps the media when it changes.

## Known limitations

- The current-desktop detection relies on undocumented registry values; a future Windows update could break it.
- Windows 11 24H2 uses a different window layout; support for it is best-effort. Please open an issue with your Windows build number if the wallpaper does not show.
- Wallpapers are tied to the desktop *number* (1, 2, 3...), not to a desktop's identity, so reordering desktops moves the assignments.
- No web/HTML or shader wallpapers yet.
- Audio plays only from the primary monitor's wallpaper.

## Contributing

Issues and pull requests are welcome.

## License

GPL-3.0 (see `LICENSE`). VDWall uses PyQt6, which is available under GPL-3.0 or a commercial license.
