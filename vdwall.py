"""
VDWall - har virtual desktop ke liye alag live (video) wallpaper. Windows 10/11, 64-bit Python.

Kaise kaam karta hai
  1. Progman ko 0x052C message bhej kar WorkerW banwata hai (icons ke peeche wali window).
  2. Har monitor ke liye ek Qt window banakar usko WorkerW ka child bana deta hai.
  3. Registry se current virtual desktop number padhta hai (har 250 ms) aur desktop badalte hi
     us desktop ka video laga deta hai.

Run  : python vdwall.py
EXE  : build_exe.bat (PyInstaller)
Config: %APPDATA%\\VDWall\\config.json
"""
import ctypes
import json
import os
import sys
import winreg
from ctypes import wintypes
from pathlib import Path

from PyQt6.QtCore import QDir, QLockFile, QObject, QPoint, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QGuiApplication, QIcon, QMovie, QPainter, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSlider, QStackedLayout,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

APP = "VDWall"
VIDEO_EXT = {".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".wmv"}
IMAGE_EXT = {".gif", ".png", ".jpg", ".jpeg", ".bmp", ".webp"}
FILE_FILTER = ("Wallpapers (" + " ".join("*" + e for e in sorted(VIDEO_EXT | IMAGE_EXT))
               + ");;All files (*)")
FIT_MODES = {
    "fill": Qt.AspectRatioMode.KeepAspectRatioByExpanding,
    "fit": Qt.AspectRatioMode.KeepAspectRatio,
    "stretch": Qt.AspectRatioMode.IgnoreAspectRatio,
}

# --------------------------------------------------------------------------- Win32 helpers
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
HWND = wintypes.HWND

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class POWER(ctypes.Structure):
    _fields_ = [("AC", ctypes.c_ubyte), ("Flag", ctypes.c_ubyte), ("Pct", ctypes.c_ubyte),
                ("Sys", ctypes.c_ubyte), ("Life", wintypes.DWORD), ("Full", wintypes.DWORD)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.FindWindowW, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_sig(user32.FindWindowExW, HWND, HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
_sig(user32.SendMessageTimeoutW, wintypes.LPARAM, HWND, wintypes.UINT, wintypes.WPARAM,
     wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
_sig(user32.EnumWindows, wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
_sig(user32.SetParent, HWND, HWND, HWND)
_sig(user32.GetWindowLongPtrW, ctypes.c_ssize_t, HWND, ctypes.c_int)
_sig(user32.SetWindowLongPtrW, ctypes.c_ssize_t, HWND, ctypes.c_int, ctypes.c_ssize_t)
_sig(user32.SetWindowPos, wintypes.BOOL, HWND, HWND, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, wintypes.UINT)
_sig(user32.GetWindowRect, wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_sig(user32.IsWindow, wintypes.BOOL, HWND)
_sig(user32.IsWindowVisible, wintypes.BOOL, HWND)
_sig(user32.IsIconic, wintypes.BOOL, HWND)
_sig(user32.IsZoomed, wintypes.BOOL, HWND)
_sig(user32.GetForegroundWindow, HWND)
_sig(user32.GetClassNameW, ctypes.c_int, HWND, wintypes.LPWSTR, ctypes.c_int)
_sig(user32.MonitorFromWindow, wintypes.HMONITOR, HWND, wintypes.DWORD)
_sig(user32.GetMonitorInfoW, wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
_sig(user32.EnumDisplayMonitors, wintypes.BOOL, wintypes.HDC, ctypes.c_void_p,
     MONITORENUMPROC, wintypes.LPARAM)
_sig(user32.SystemParametersInfoW, wintypes.BOOL, wintypes.UINT, wintypes.UINT,
     ctypes.c_void_p, wintypes.UINT)
dwmapi = ctypes.WinDLL("dwmapi")
shell32 = ctypes.WinDLL("shell32")
_sig(dwmapi.DwmGetWindowAttribute, ctypes.c_long, HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
_sig(shell32.SHQueryUserNotificationState, ctypes.c_long, ctypes.POINTER(ctypes.c_int))
_sig(user32.GetWindowTextLengthW, ctypes.c_int, HWND)
_sig(user32.GetWindowThreadProcessId, wintypes.DWORD, HWND, ctypes.POINTER(wintypes.DWORD))
_sig(kernel32.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_sig(kernel32.QueryFullProcessImageNameW, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
     wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
_sig(kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_POPUP, WS_CHILD = 0x80000000, 0x40000000
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_APPWINDOW = 0x80, 0x08000000, 0x40000
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                 "SHELLDLL_DefView", "Windows.UI.Core.CoreWindow"}


def find_wallpaper_parent():
    """Icons ke peeche wali WorkerW (ya Win11 24H2 par uska equivalent) dhoondhta hai."""
    progman = user32.FindWindowW("Progman", None)
    res = ctypes.c_size_t()
    user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, ctypes.byref(res))
    found = []

    def cb(hwnd, _lp):
        if user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            w = user32.FindWindowExW(None, hwnd, "WorkerW", None)
            if w:
                found.append(w)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if found:
        return found[0]
    # Windows 11 24H2: WorkerW ab Progman ka child hota hai
    return user32.FindWindowExW(progman, None, "WorkerW", None) or progman


def physical_monitors():
    """Har monitor ka (left, top, right, bottom) physical pixels me; primary pehle."""
    rects = []

    def cb(_m, _dc, lprc, _lp):
        r = lprc.contents
        rects.append((r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    rects.sort(key=lambda r: (r[0] != 0 or r[1] != 0, r[0], r[1]))
    return rects


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def on_battery():
    s = POWER()
    return bool(kernel32.GetSystemPowerStatus(ctypes.byref(s))) and s.AC == 0


def _pid_of(hwnd):
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _cloaked(hwnd):
    """Dusre virtual desktop ki (ya hidden UWP) windows DWM me 'cloaked' hoti hain."""
    v = wintypes.DWORD(0)
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), 4)  # DWMWA_CLOAKED
    return v.value != 0


def covered_monitors(mode, own_pid):
    """Un monitors ke rects jinhe koi fullscreen (mode='maximized' me maximized bhi) window dhak rahi hai.
    Minimized windows aur dusre virtual desktop ki windows count nahi hoti, isliye minimize/restore
    karte hi wallpaper apne aap resume/pause ho jaata hai."""
    found = set()

    def cb(hwnd, _lp):
        if (not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd)
                or not user32.GetWindowTextLengthW(hwnd)
                or class_name(hwnd) in SHELL_CLASSES
                or user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW
                or _cloaked(hwnd) or _pid_of(hwnd) == own_pid):
            return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))
        m = mi.rcMonitor
        full = r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
        if full or (mode == "maximized" and user32.IsZoomed(hwnd)):
            found.add((m.left, m.top, m.right, m.bottom))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def d3d_fullscreen():
    """Exclusive-fullscreen game (D3D) ya presentation mode chal raha hai?"""
    st = ctypes.c_int(0)
    return shell32.SHQueryUserNotificationState(ctypes.byref(st)) == 0 and st.value in (3, 4)


def foreground_exe():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    h = kernel32.OpenProcess(0x1000, False, _pid_of(hwnd))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        return os.path.basename(buf.value).lower() if ok else ""
    finally:
        kernel32.CloseHandle(h)


# --------------------------------------------------------------------------- virtual desktops
_EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Explorer"
_sid = wintypes.DWORD(0)
kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(_sid))


def _reg(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def virtual_desktops():
    """(current_desktop_1_based, total). Undocumented registry values use hote hain."""
    raw = _reg(_EXPLORER + r"\VirtualDesktops", "VirtualDesktopIDs")
    if not raw:
        return 1, 1
    ids = [bytes(raw[i:i + 16]) for i in range(0, len(raw), 16)]
    cur = (_reg(_EXPLORER + rf"\SessionInfo\{_sid.value}\VirtualDesktops", "CurrentVirtualDesktop")
           or _reg(_EXPLORER + r"\VirtualDesktops", "CurrentVirtualDesktop"))
    try:
        return ids.index(bytes(cur)) + 1, len(ids)
    except (ValueError, TypeError):
        return 1, len(ids)


# --------------------------------------------------------------------------- config
CFG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP
DEFAULTS = {"assignments": {}, "fit": "fill", "volume": 0, "muted": True, "speed": 1.0,
            "pause_mode": "maximized", "pause_on_battery": True, "autostart": False,
            "game_mode": True, "game_exes": []}


class Config:
    def __init__(self):
        self.file = CFG_DIR / "config.json"
        self.d = json.loads(json.dumps(DEFAULTS))
        try:
            self.d.update(json.loads(self.file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self):
        CFG_DIR.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(self.d, indent=2, ensure_ascii=False), encoding="utf-8")

    def path_for(self, desktop, monitor):
        """Pehle us desktop ka, warna 'default' ka; monitor-specific pehle, phir 'all'."""
        for dk in (str(desktop), "default"):
            m = self.d["assignments"].get(dk, {})
            for mk in (str(monitor), "all"):
                if m.get(mk):
                    return m[mk]
        return None

    def assigned(self, dk, mk):
        return self.d["assignments"].get(dk, {}).get(mk)

    def assign(self, dk, mk, path):
        a = self.d["assignments"].setdefault(dk, {})
        if path:
            a[mk] = path
        else:
            a.pop(mk, None)
        self.save()


def launch_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw}" "{Path(__file__).resolve()}" --background'


def set_autostart(on):
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
    with key:
        if on:
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP)
            except OSError:
                pass


# --------------------------------------------------------------------------- wallpaper surface
class ImageView(QWidget):
    """GIF / image ke liye (fit modes ke saath)."""

    def __init__(self):
        super().__init__()
        self.pix, self.movie, self.fit = None, None, "fill"

    def load(self, path):
        self.clear()
        if path.lower().endswith(".gif"):
            self.movie = QMovie(path)
            self.movie.frameChanged.connect(self.update)
            self.movie.start()
        else:
            self.pix = QPixmap(path)
        self.update()

    def clear(self):
        if self.movie:
            self.movie.stop()
        self.movie = self.pix = None

    def paintEvent(self, _e):
        pm = self.movie.currentPixmap() if self.movie else self.pix
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.black)
        if pm is None or pm.isNull():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r, s = self.rect(), pm.size()
        if self.fit == "stretch":
            target = QRectF(r)
        else:
            kx, ky = r.width() / s.width(), r.height() / s.height()
            k = max(kx, ky) if self.fit == "fill" else min(kx, ky)
            w, h = s.width() * k, s.height() * k
            target = QRectF((r.width() - w) / 2, (r.height() - h) / 2, w, h)
        p.drawPixmap(target, pm, QRectF(pm.rect()))


class Surface(QWidget):
    """Ek monitor ka wallpaper window (WorkerW ka child)."""

    def __init__(self, parent_hwnd, rect, audible):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setStyleSheet("background: black;")
        self.audible, self.rect_phys, self.parent_hwnd = audible, rect, parent_hwnd
        self.loaded, self.is_video, self.paused = None, True, False

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.video = QVideoWidget()
        self.player.setVideoOutput(self.video)
        self.image = ImageView()
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.video)
        self.stack.addWidget(self.image)

        self.hwnd = int(self.winId())
        user32.SetParent(self.hwnd, parent_hwnd)
        st = user32.GetWindowLongPtrW(self.hwnd, GWL_STYLE)
        user32.SetWindowLongPtrW(self.hwnd, GWL_STYLE, (st & ~WS_POPUP) | WS_CHILD)
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE,
                                 (ex | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW)

    def place(self):
        pr = wintypes.RECT()
        user32.GetWindowRect(self.parent_hwnd, ctypes.byref(pr))
        l, t, r, b = self.rect_phys
        # HWND_BOTTOM, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED
        user32.SetWindowPos(self.hwnd, 1, l - pr.left, t - pr.top, r - l, b - t, 0x10 | 0x40 | 0x20)

    def show_media(self, path, d, state="play"):
        """state: 'play' | 'pause' (last frame dikhta rehta hai) | 'release' (poora unload + hide)."""
        if not path or state == "release":
            self.loaded = None
            self.player.stop()
            self.player.setSource(QUrl())
            self.image.clear()
            self.hide()
            return
        if not self.isVisible():
            self.show()
            self.place()
            QTimer.singleShot(300, self.place)
        self.is_video = Path(path).suffix.lower() not in IMAGE_EXT
        if path != self.loaded:
            self.loaded = path
            if self.is_video:
                self.image.clear()
                self.player.setSource(QUrl.fromLocalFile(path))
            else:
                self.player.stop()
                self.player.setSource(QUrl())
                self.image.load(path)
        self.stack.setCurrentWidget(self.video if self.is_video else self.image)
        self.video.setAspectRatioMode(FIT_MODES[d["fit"]])
        self.image.fit = d["fit"]
        self.image.update()
        self.audio.setVolume(d["volume"] / 100)
        self.audio.setMuted(d["muted"] or not self.audible)
        self.player.setPlaybackRate(d["speed"])
        self.set_paused(state == "pause")

    def set_paused(self, paused):
        self.paused = paused
        if self.loaded is None:
            return
        if self.is_video:
            (self.player.pause if paused else self.player.play)()
        elif self.image.movie:
            self.image.movie.setPaused(paused)

    def shutdown(self):
        self.player.stop()
        self.image.clear()
        self.close()
        self.deleteLater()


# --------------------------------------------------------------------------- manager
class Manager(QObject):
    desktop_changed = pyqtSignal(int, int)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.surfaces, self.monitors = cfg, [], []
        self.parent_hwnd = None
        self.desktop, self.total = virtual_desktops()
        self.user_paused = False
        self.states = []
        self.rebuild()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        app = QGuiApplication.instance()
        for sig in (app.screenAdded, app.screenRemoved):
            sig.connect(lambda *_: QTimer.singleShot(1500, self.rebuild))

    def rebuild(self):
        for s in self.surfaces:
            s.shutdown()
        self.surfaces = []
        self.states = []
        self.parent_hwnd = find_wallpaper_parent()
        self.monitors = physical_monitors()
        for i, rect in enumerate(self.monitors):
            self.surfaces.append(Surface(self.parent_hwnd, rect, audible=(i == 0)))
        self.apply()

    def apply(self):
        if len(self.states) != len(self.surfaces):
            self.states = ["play"] * len(self.surfaces)
        for i, s in enumerate(self.surfaces):
            path = self.cfg.path_for(self.desktop, i)
            s.show_media(path if path and os.path.exists(path) else None, self.cfg.d, self.states[i])

    def tick(self):
        if not user32.IsWindow(self.parent_hwnd):  # Explorer restart hua
            self.rebuild()
            return
        cur, total = virtual_desktops()
        if (cur, total) != (self.desktop, self.total):
            changed = cur != self.desktop
            self.desktop, self.total = cur, total
            if changed:
                self.apply()
            self.desktop_changed.emit(cur, total)
        states = self._states()
        if states != self.states:
            self.states = states
            self.apply()

    def _states(self):
        """Har monitor ke liye 'play' / 'pause' / 'release'."""
        d, n = self.cfg.d, len(self.surfaces)
        if d["game_mode"] and (d3d_fullscreen()
                               or (d["game_exes"] and foreground_exe() in d["game_exes"])):
            return ["release"] * n
        base = self.user_paused or (d["pause_on_battery"] and on_battery())
        covered = covered_monitors(d["pause_mode"], os.getpid()) if d["pause_mode"] != "off" else set()
        return ["pause" if base or self.monitors[i] in covered else "play" for i in range(n)]

    def shutdown(self):
        self.timer.stop()
        for s in self.surfaces:
            s.shutdown()
        self.surfaces = []
        user32.SystemParametersInfoW(0x14, 0, None, 0)  # normal wallpaper wapas repaint


# --------------------------------------------------------------------------- UI
class SettingsWindow(QWidget):
    def __init__(self, mgr):
        super().__init__()
        self.mgr, self.cfg = mgr, mgr.cfg
        self.setWindowTitle("VDWall - per-desktop live wallpaper")
        self.setMinimumWidth(480)
        d = self.cfg.d

        self.desk, self.mon = QComboBox(), QComboBox()
        self.path_lbl = QLabel("-")
        self.path_lbl.setWordWrap(True)
        pick, clear = QPushButton("Choose file..."), QPushButton("Clear")
        row = QHBoxLayout()
        row.addWidget(pick)
        row.addWidget(clear)

        box1 = QGroupBox("Wallpaper assignment")
        f1 = QFormLayout(box1)
        f1.addRow("Desktop", self.desk)
        f1.addRow("Monitor", self.mon)
        f1.addRow("File", self.path_lbl)
        f1.addRow(row)

        self.fit = QComboBox()
        for t, k in (("Fill (crop)", "fill"), ("Fit (letterbox)", "fit"), ("Stretch", "stretch")):
            self.fit.addItem(t, k)
        self.fit.setCurrentIndex(self.fit.findData(d["fit"]))
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(d["volume"])
        self.mute = QCheckBox("Mute (audio sirf primary monitor ke wallpaper se aata hai)")
        self.mute.setChecked(d["muted"])
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.25, 4.0)
        self.speed.setSingleStep(0.25)
        self.speed.setValue(d["speed"])
        self.pause = QComboBox()
        for t, k in (("Never", "off"), ("Only when an app is fullscreen", "fullscreen"),
                     ("When an app is maximized or fullscreen", "maximized")):
            self.pause.addItem(t, k)
        self.pause.setCurrentIndex(self.pause.findData(d["pause_mode"]))
        self.batt = QCheckBox("Pause on battery")
        self.batt.setChecked(d["pause_on_battery"])
        self.game = QCheckBox("Game mode: game chalte hi wallpaper poora band (memory bhi free)")
        self.game.setChecked(d["game_mode"])
        self.games = QLineEdit(", ".join(d["game_exes"]))
        self.games.setPlaceholderText("valorant.exe, GTA5.exe  (fullscreen D3D games apne aap pakde jaate hain)")
        self.auto = QCheckBox("Start with Windows")
        self.auto.setChecked(d["autostart"])

        box2 = QGroupBox("Playback")
        f2 = QFormLayout(box2)
        f2.addRow("Scaling", self.fit)
        f2.addRow("Volume", self.vol)
        f2.addRow(self.mute)
        f2.addRow("Speed", self.speed)
        f2.addRow("Auto-pause", self.pause)
        f2.addRow(self.batt)
        f2.addRow(self.game)
        f2.addRow("Game list (.exe)", self.games)
        f2.addRow(self.auto)

        lay = QVBoxLayout(self)
        lay.addWidget(box1)
        lay.addWidget(box2)

        self.refresh_desktops()
        self.refresh_monitors()
        self.desk.currentIndexChanged.connect(self.refresh_path)
        self.mon.currentIndexChanged.connect(self.refresh_path)
        self.games.editingFinished.connect(self.settings_changed)
        pick.clicked.connect(self.choose)
        clear.clicked.connect(lambda: self.set_path(None))
        for sig in (self.fit.currentIndexChanged, self.vol.valueChanged, self.mute.toggled,
                    self.speed.valueChanged, self.pause.currentIndexChanged,
                    self.batt.toggled, self.auto.toggled, self.game.toggled):
            sig.connect(self.settings_changed)
        mgr.desktop_changed.connect(lambda *_: self.refresh_desktops())

    def showEvent(self, e):
        self.refresh_desktops()
        self.refresh_monitors()
        super().showEvent(e)

    def refresh_desktops(self):
        sel = self.desk.currentData() or str(self.mgr.desktop)
        self.desk.blockSignals(True)
        self.desk.clear()
        self.desk.addItem("Default (jin desktops ka apna wallpaper nahi)", "default")
        for i in range(1, self.mgr.total + 1):
            self.desk.addItem(f"Desktop {i}" + ("   <- current" if i == self.mgr.desktop else ""), str(i))
        self.desk.setCurrentIndex(max(self.desk.findData(sel), 0))
        self.desk.blockSignals(False)
        self.refresh_path()

    def refresh_monitors(self):
        n = len(self.mgr.monitors)
        if self.mon.count() == n + 1:
            return
        self.mon.blockSignals(True)
        self.mon.clear()
        self.mon.addItem("All monitors", "all")
        for i in range(n):
            self.mon.addItem(f"Monitor {i + 1}" + (" (primary)" if i == 0 else ""), str(i))
        self.mon.blockSignals(False)
        self.refresh_path()

    def refresh_path(self):
        p = self.cfg.assigned(self.desk.currentData() or "default", self.mon.currentData() or "all")
        self.path_lbl.setText(p or "- (kuch set nahi)")

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Wallpaper chuno", "", FILE_FILTER)
        if path:
            self.set_path(path)

    def set_path(self, path):
        self.cfg.assign(self.desk.currentData() or "default", self.mon.currentData() or "all", path)
        self.refresh_path()
        self.mgr.apply()

    def settings_changed(self, *_):
        d = self.cfg.d
        d.update(fit=self.fit.currentData(), volume=self.vol.value(), muted=self.mute.isChecked(),
                 speed=self.speed.value(), pause_mode=self.pause.currentData(),
                 pause_on_battery=self.batt.isChecked(), autostart=self.auto.isChecked(),
                 game_mode=self.game.isChecked(),
                 game_exes=[x.strip().lower() for x in self.games.text().split(",") if x.strip()])
        self.cfg.save()
        set_autostart(d["autostart"])
        self.mgr.apply()


def make_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#3b82f6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setBrush(QColor("white"))
    p.drawPolygon([QPoint(26, 20), QPoint(26, 44), QPoint(46, 32)])
    p.end()
    return QIcon(pm)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(QDir.temp().filePath("vdwall.lock"))
    if not lock.tryLock(100):
        return 0  # pehle se chal raha hai

    cfg = Config()
    mgr = Manager(cfg)
    win = SettingsWindow(mgr)
    app.aboutToQuit.connect(mgr.shutdown)

    icon = make_icon()
    win.setWindowIcon(icon)
    tray = QSystemTrayIcon(icon)
    tray.setToolTip(APP)
    menu = QMenu()
    a_open = QAction("Settings...", menu)
    a_pause = QAction("Pause wallpaper", menu, checkable=True)
    a_reload = QAction("Reload", menu)
    a_exit = QAction("Exit", menu)
    for a in (a_open, a_pause, a_reload):
        menu.addAction(a)
    menu.addSeparator()
    menu.addAction(a_exit)
    a_open.triggered.connect(lambda: (win.show(), win.raise_(), win.activateWindow()))
    a_pause.toggled.connect(lambda v: setattr(mgr, "user_paused", v))
    a_reload.triggered.connect(mgr.rebuild)
    a_exit.triggered.connect(app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: a_open.trigger()
                           if r == QSystemTrayIcon.ActivationReason.DoubleClick else None)
    tray.show()

    if "--background" not in sys.argv or not cfg.d["assignments"]:
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
