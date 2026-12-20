
import csv
import logging
import os
import sys
import ctypes
import subprocess
from datetime import datetime, timezone, timedelta

from PySide6.QtCore import (
    Qt, QSize, QRect, QRectF, QTimer, QPropertyAnimation,
    QEasingCurve, QPoint, QFileInfo
)
from PySide6.QtGui import (
    QCursor, QPainter, QColor, QPen, QFont, QPainterPath
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QHBoxLayout, QLabel,
    QToolButton, QFileIconProvider, QStyle
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

APPDATA = os.environ.get("APPDATA", "")
PROGRAMDATA = os.environ.get("PROGRAMDATA", r"C:\ProgramData")

USER_START_MENU = os.path.join(
    APPDATA, "Microsoft", "Windows", "Start Menu", "Programs"
)

COMMON_START_MENU = os.path.join(
    PROGRAMDATA, "Microsoft", "Windows", "Start Menu", "Programs"
)

STARTUP_FOLDER = os.path.join(
    APPDATA, "Microsoft", "Windows", "Start Menu",
    "Programs", "Startup"
)

DOCK_WIDTH = 330
DOCK_HEIGHT = 62

PANEL_WIDTH = 390
PANEL_HEIGHT = 52

IST = timezone(timedelta(hours=5, minutes=30))


# ---------------------------------------------------------
# APP SHORTCUT DISCOVERY
# ---------------------------------------------------------

APP_SEARCH_NAMES = {
    "Comet": ["comet"],
    "Visual Studio Code": ["visual studio code", "vs code", "code"],
    "LibreOffice": ["libreoffice"],
    "Antigravity": ["antigravity"],
}


def find_shortcut(app_name):
    """Search Windows Start Menu folders for an app shortcut."""

    search_roots = [
        USER_START_MENU,
        COMMON_START_MENU,
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop"),
    ]

    keywords = APP_SEARCH_NAMES.get(app_name, [app_name.lower()])

    matches = []

    for root in search_roots:
        if not os.path.isdir(root):
            continue

        for current, _, files in os.walk(root):
            for filename in files:
                if not filename.lower().endswith(".lnk"):
                    continue

                full_path = os.path.join(current, filename)
                searchable = (
                    filename.lower() + " " + current.lower()
                )

                if any(keyword in searchable for keyword in keywords):
                    matches.append(full_path)

    if not matches:
        return None

    exact_matches = [
        match for match in matches
        if os.path.splitext(os.path.basename(match))[0].casefold()
        == app_name.casefold()
    ]
    if exact_matches:
        return sorted(exact_matches, key=str.casefold)[0]

    regular_matches = [
        match for match in matches
        if "safe mode" not in os.path.basename(match).casefold()
    ]
    return sorted(regular_matches or matches, key=str.casefold)[0]


def find_executable(candidates):
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return None


def get_app_path(app_name):
    if app_name == "File Explorer":
        return r"C:\Windows\explorer.exe"

    if app_name == "Windows Settings":
        return "settings"

    shortcut = find_shortcut(app_name)
    if shortcut:
        return shortcut

    local = os.environ.get("LOCALAPPDATA", "")

    candidates = {
        "Visual Studio Code": [
            os.path.join(
                local, "Programs", "Microsoft VS Code", "Code.exe"
            ),
            r"C:\Program Files\Microsoft VS Code\Code.exe",
        ],
        "Antigravity": [
            os.path.join(
                local, "Programs", "Antigravity", "Antigravity.exe"
            ),
        ],
        "Comet": [
            os.path.join(
                local, "Programs", "Comet", "Comet.exe"
            ),
            os.path.join(
                local, "Programs", "Perplexity", "Comet.exe"
            ),
        ],
        "LibreOffice": [
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ],
    }

    return find_executable(candidates.get(app_name, []))


# ---------------------------------------------------------
# WINDOWS ACRYLIC GLASS EFFECT
# ---------------------------------------------------------

def enable_acrylic(window):
    """Apply Windows acrylic blur where supported."""

    try:
        class ACCENTPOLICY(ctypes.Structure):
            _fields_ = [
                ("AccentState", ctypes.c_int),
                ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_int),
                ("AnimationId", ctypes.c_int),
            ]

        class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
            _fields_ = [
                ("Attribute", ctypes.c_int),
                ("Data", ctypes.POINTER(ACCENTPOLICY)),
                ("SizeOfData", ctypes.c_size_t),
            ]

        accent = ACCENTPOLICY()
        accent.AccentState = 4
        accent.AccentFlags = 2
        accent.GradientColor = 0xB8202020

        data = WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = 19
        data.Data = ctypes.pointer(accent)
        data.SizeOfData = ctypes.sizeof(accent)

        hwnd = int(window.winId())

        result = ctypes.windll.user32.SetWindowCompositionAttribute(
            hwnd, ctypes.byref(data)
        )
        if result:
            return True
        if not getattr(window, "_acrylic_warning_shown", False):
            logger.warning(
                "Windows declined the acrylic effect; using the translucent fallback."
            )
            window._acrylic_warning_shown = True
        return False

    except (AttributeError, OSError) as error:
        if not getattr(window, "_acrylic_warning_shown", False):
            logger.warning("Windows acrylic effect could not be enabled: %s", error)
            window._acrylic_warning_shown = True
        return False


# ---------------------------------------------------------
# WINDOW ANIMATION
# ---------------------------------------------------------

def animate_window(window, target_geometry, showing):
    if hasattr(window, "_animation") and window._animation:
        if window._animation.state() == QPropertyAnimation.Running:
            window._animation.stop()

    if showing:
        window.show()
        window.raise_()

    animation = QPropertyAnimation(window, b"geometry")
    animation.setDuration(220)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.setStartValue(window.geometry())
    animation.setEndValue(target_geometry)

    window._animation = animation
    window._animation_showing = showing

    if not showing:
        animation.finished.connect(window.hide)

    animation.start()


# ---------------------------------------------------------
# CUSTOM DOCK APP BUTTON
# ---------------------------------------------------------

class DockButton(QToolButton):

    def __init__(self, name, icon, callback):
        super().__init__()

        self.app_name = name
        self.normal_size = 30
        self.current_size = 30
        self.max_size = 38
        self.running = False

        self.setFixedSize(44, 48)
        self.setCursor(Qt.PointingHandCursor)
        self.setIcon(icon)
        self.setIconSize(QSize(30, 30))
        self.clicked.connect(callback)
        self.setToolTip(name)
        self.setStyleSheet("""
            QToolButton {
                background: transparent;
                border: none;
                border-radius: 11px;
            }
            QToolButton:hover {
                background: rgba(255,255,255,24);
            }
        """)

    def set_magnification(self, distance):
        if distance < 1:
            size = self.max_size
        else:
            size = self.normal_size + int(
                (self.max_size - self.normal_size)
                * max(0, 1 - distance / 75)
            )

        self.current_size = size
        self.setIconSize(QSize(size, size))

    def paintEvent(self, event):
        super().paintEvent(event)

        if self.running:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(235, 235, 245, 220))
            painter.drawEllipse(
                self.width() // 2 - 2,
                self.height() - 4,
                4, 4
            )
            painter.end()


# ---------------------------------------------------------
# BOTTOM DOCK
# ---------------------------------------------------------

class Dock(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.Tool |
            Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        self.setFixedSize(DOCK_WIDTH, DOCK_HEIGHT)

        self.buttons = []
        self.app_paths = {}

        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(4)

        apps = [
            "Comet",
            "Visual Studio Code",
            "File Explorer",
            "Windows Settings",
            "LibreOffice",
            "Antigravity",
        ]

        provider = QFileIconProvider()

        for app_name in apps:
            path = get_app_path(app_name)
            self.app_paths[app_name] = path

            if path and path.lower().endswith(".lnk"):
                icon = provider.icon(QFileInfo(path))
            elif path and os.path.exists(path):
                icon = provider.icon(QFileInfo(path))
            else:
                icon = self.style().standardIcon(
                    QStyle.SP_ComputerIcon
                )

            button = DockButton(
                app_name,
                icon,
                lambda _checked=False, n=app_name: self.launch_app(n)
            )

            self.buttons.append(button)
            layout.addWidget(button)

        self.place_at_bottom()
        self.hide()

        self.running_timer = QTimer(self)
        self.running_timer.timeout.connect(self.update_running_apps)
        self.running_timer.start(4000)

    def place_at_bottom(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + (screen.width() - self.width()) // 2
        y = screen.y() + screen.height() - self.height() - 12
        self.move(x, y)

    def show_dock(self):
        animation = getattr(self, "_animation", None)
        if self.isVisible() and (
            animation is None
            or animation.state() != QPropertyAnimation.Running
            or getattr(self, "_animation_showing", False)
        ):
            return

        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + (screen.width() - self.width()) // 2
        y = screen.y() + screen.height() - self.height() - 12

        target = QRect(x, y, self.width(), self.height())
        start = QRect(x, y + 18, self.width(), self.height())

        if not self.isVisible():
            self.setGeometry(start)
        enable_acrylic(self)
        animate_window(self, target, True)

    def hide_dock(self):
        if not self.isVisible():
            return

        animation = getattr(self, "_animation", None)
        if (
            animation is not None
            and animation.state() == QPropertyAnimation.Running
            and not getattr(self, "_animation_showing", False)
        ):
            return

        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + (screen.width() - self.width()) // 2
        y = screen.y() + screen.height() - self.height() + 8

        target = QRect(x, y, self.width(), self.height())
        animate_window(self, target, False)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        painter.setPen(QPen(QColor(255, 255, 255, 35), 1))
        painter.setBrush(QColor(27, 29, 36, 185))
        painter.drawRoundedRect(rect, 19, 19)

        painter.setPen(QPen(QColor(255, 255, 255, 22), 1))
        painter.drawLine(
            20, 3, self.width() - 20, 3
        )

        painter.end()

    def enterEvent(self, _event):
        self.setCursor(Qt.ArrowCursor)

    def mouseMoveEvent(self, event):
        cursor_x = event.globalPosition().x()

        for button in self.buttons:
            center = button.mapToGlobal(
                QPoint(button.width() // 2, 0)
            ).x()

            distance = abs(cursor_x - center)
            button.set_magnification(distance)

        super().mouseMoveEvent(event)

    def leaveEvent(self, _event):
        for button in self.buttons:
            button.set_magnification(1000)

    def launch_app(self, app_name):
        path = self.app_paths.get(app_name)

        try:
            if app_name == "Windows Settings":
                subprocess.Popen(
                    ["explorer.exe", "ms-settings:"]
                )
            elif path and os.path.exists(path):
                os.startfile(path)
            elif app_name == "File Explorer":
                os.startfile("explorer.exe")
            else:
                print(f"Could not find {app_name}.")
        except OSError as error:
            logger.error("Could not launch %s: %s", app_name, error)

    def update_running_apps(self):
        try:
            result = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                creationflags=getattr(
                    subprocess, "CREATE_NO_WINDOW", 0
                ),
                timeout=3
            )

            if result.returncode != 0:
                raise subprocess.SubprocessError(
                    result.stderr.strip()
                    or f"tasklist exited with code {result.returncode}"
                )

            running_processes = {
                row[0].casefold()
                for row in csv.reader(result.stdout.splitlines())
                if row
            }

            process_names = {
                "Comet": {"comet.exe"},
                "Visual Studio Code": {"code.exe"},
                "File Explorer": {"explorer.exe"},
                "Windows Settings": {"systemsettings.exe"},
                "LibreOffice": {"soffice.exe"},
                "Antigravity": {"antigravity.exe"},
            }

            for button in self.buttons:
                names = process_names.get(button.app_name, set())
                button.running = not names.isdisjoint(running_processes)
                button.update()

        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("Running applications could not be checked: %s", error)
            self.running_timer.stop()


# ---------------------------------------------------------
# SYSTEM PANEL ICON BUTTONS
# ---------------------------------------------------------

class SystemButton(QWidget):

    def __init__(self, icon_type, callback):
        super().__init__()

        self.icon_type = icon_type
        self.callback = callback
        self.setFixedSize(28, 32)
        self.setCursor(Qt.PointingHandCursor)
        self.hovered = False

    def enterEvent(self, _event):
        self.hovered = True
        self.update()

    def leaveEvent(self, _event):
        self.hovered = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.callback()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        if self.hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 25))
            painter.drawRoundedRect(
                QRectF(0, 0, 28, 32), 8, 8
            )

        painter.setPen(
            QPen(QColor(245, 245, 250), 1.8,
                 Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        )

        if self.icon_type == "wifi":
            path = QPainterPath()
            path.moveTo(5, 12)
            path.quadTo(14, 3, 23, 12)
            path.moveTo(8, 16)
            path.quadTo(14, 10, 20, 16)
            path.moveTo(11, 20)
            path.quadTo(14, 17, 17, 20)
            painter.drawPath(path)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(245, 245, 250))
            painter.drawEllipse(12, 23, 4, 4)

        elif self.icon_type == "bluetooth":
            path = QPainterPath()
            path.moveTo(14, 5)
            path.lineTo(14, 27)
            path.moveTo(14, 5)
            path.lineTo(21, 11)
            path.lineTo(8, 22)
            path.moveTo(14, 27)
            path.lineTo(21, 21)
            path.lineTo(8, 10)
            painter.drawPath(path)

        elif self.icon_type == "settings":
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(245, 245, 250))
            painter.drawEllipse(6, 8, 16, 16)
            painter.setBrush(QColor(45, 47, 55))
            painter.drawEllipse(11, 13, 6, 6)

        painter.end()


# ---------------------------------------------------------
# CIRCULAR BATTERY GAUGE
# ---------------------------------------------------------

class BatteryGauge(QWidget):

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_byte),
            ("BatteryFlag", ctypes.c_byte),
            ("BatteryLifePercent", ctypes.c_byte),
            ("SystemStatusFlag", ctypes.c_byte),
            ("BatteryLifeTime", ctypes.c_uint32),
            ("BatteryFullLifeTime", ctypes.c_uint32),
        ]

    def __init__(self):
        super().__init__()

        self.setFixedSize(36, 36)
        self.percentage = None
        self.charging = False

        self.update_battery()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_battery)
        self.timer.start(5000)

    def update_battery(self):
        try:
            status = self.SYSTEM_POWER_STATUS()

            result = ctypes.windll.kernel32.GetSystemPowerStatus(
                ctypes.byref(status)
            )

            if result:
                percent = int(status.BatteryLifePercent)

                self.percentage = (
                    percent if percent <= 100 else None
                )

                self.charging = bool(status.BatteryFlag & 8)
            else:
                self.percentage = None
                self.charging = False
                logger.warning("GetSystemPowerStatus returned failure.")

        except (AttributeError, OSError) as error:
            self.percentage = None
            self.charging = False
            logger.warning("Windows battery status could not be read: %s", error)

        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(3, 3, 30, 30)

        # Background ring
        painter.setPen(
            QPen(
                QColor(255, 255, 255, 45),
                3,
                Qt.SolidLine,
                Qt.RoundCap
            )
        )
        painter.drawArc(rect, 0, 360 * 16)

        if self.percentage is not None:
            if self.percentage <= 15:
                ring_color = QColor(255, 95, 95)
            elif self.percentage <= 30:
                ring_color = QColor(255, 190, 90)
            else:
                ring_color = QColor(150, 220, 175)

            painter.setPen(
                QPen(
                    ring_color,
                    3,
                    Qt.SolidLine,
                    Qt.RoundCap
                )
            )

            span = int(
                -360 * self.percentage / 100 * 16
            )

            painter.drawArc(rect, 90 * 16, span)

            painter.setPen(QColor(255, 255, 255))
            font = QFont("Segoe UI", 8)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)

            painter.drawText(
                QRectF(0, 0, 36, 36),
                Qt.AlignCenter,
                str(self.percentage)
            )
        else:
            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                QRectF(0, 0, 36, 36),
                Qt.AlignCenter,
                "--"
            )

        if self.charging:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 220, 120))
            bolt = QPainterPath()
            bolt.moveTo(27, 1)
            bolt.lineTo(23, 7)
            bolt.lineTo(26, 7)
            bolt.lineTo(24, 12)
            bolt.lineTo(31, 5)
            bolt.lineTo(27, 5)
            bolt.closeSubpath()
            painter.drawPath(bolt)

        painter.end()


# ---------------------------------------------------------
# TOP-RIGHT SYSTEM PANEL
# ---------------------------------------------------------

class SystemPanel(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.Tool |
            Qt.WindowStaysOnTopHint
        )

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(PANEL_WIDTH, PANEL_HEIGHT)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(5)

        self.wifi = SystemButton(
            "wifi",
            lambda: self.open_settings("ms-settings:network-wifi")
        )

        self.bluetooth = SystemButton(
            "bluetooth",
            lambda: self.open_settings("ms-settings:bluetooth")
        )

        self.clock = QLabel()
        self.clock.setAlignment(Qt.AlignCenter)
        self.clock.setStyleSheet("""
            QLabel {
                color: rgba(255,255,255,235);
                font-family: 'Segoe UI';
                font-size: 11px;
                font-weight: 500;
                background: transparent;
            }
        """)

        self.battery = BatteryGauge()

        self.settings = SystemButton(
            "settings",
            lambda: self.open_settings("ms-settings:")
        )

        layout.addWidget(self.wifi)
        layout.addWidget(self.bluetooth)
        layout.addSpacing(4)
        layout.addWidget(self.clock, 1)
        layout.addSpacing(4)
        layout.addWidget(self.battery)
        layout.addWidget(self.settings)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)

        self.update_clock()
        self.place_at_top()
        self.hide()

    def update_clock(self):
        now = datetime.now(IST)
        self.clock.setText(
            now.strftime("%I:%M %p  ·  %d %b")
        )

    def place_at_top(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + screen.width() - self.width() - 14
        y = screen.y() + 10
        self.move(x, y)

    def show_panel(self):
        animation = getattr(self, "_animation", None)
        if self.isVisible() and (
            animation is None
            or animation.state() != QPropertyAnimation.Running
            or getattr(self, "_animation_showing", False)
        ):
            return

        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + screen.width() - self.width() - 14
        y = screen.y() + 10

        target = QRect(x, y, self.width(), self.height())
        start = QRect(x, y - 14, self.width(), self.height())

        if not self.isVisible():
            self.setGeometry(start)
        enable_acrylic(self)
        animate_window(self, target, True)

    def hide_panel(self):
        if not self.isVisible():
            return

        animation = getattr(self, "_animation", None)
        if (
            animation is not None
            and animation.state() == QPropertyAnimation.Running
            and not getattr(self, "_animation_showing", False)
        ):
            return

        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        x = screen.x() + screen.width() - self.width() - 14
        y = screen.y() - self.height() - 8

        target = QRect(x, y, self.width(), self.height())
        animate_window(self, target, False)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        painter.setPen(QPen(QColor(255, 255, 255, 35), 1))
        painter.setBrush(QColor(27, 29, 36, 185))
        painter.drawRoundedRect(rect, 18, 18)

        painter.end()

    @staticmethod
    def open_settings(uri):
        try:
            subprocess.Popen(["explorer.exe", uri])
        except OSError as error:
            logger.error("Could not open Windows Settings: %s", error)


# ---------------------------------------------------------
# CURSOR EDGE DETECTION
# ---------------------------------------------------------

class CursorManager:

    def __init__(self, dock, panel):
        self.dock = dock
        self.panel = panel

        self.timer = QTimer(dock)
        self.timer.timeout.connect(self.check_cursor)
        self.timer.start(100)

        self.dock_leave_timer = QTimer(dock)
        self.dock_leave_timer.setSingleShot(True)
        self.dock_leave_timer.timeout.connect(
            self.dock.hide_dock
        )

        self.panel_leave_timer = QTimer(panel)
        self.panel_leave_timer.setSingleShot(True)
        self.panel_leave_timer.timeout.connect(
            self.panel.hide_panel
        )

    def check_cursor(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        screen = screen.geometry()
        cursor = QCursor.pos()

        bottom_zone = (
            cursor.y() >= screen.bottom() - 3
            and screen.left() + screen.width() * 0.30
            <= cursor.x()
            <= screen.left() + screen.width() * 0.70
        )

        top_zone = (
            cursor.y() <= screen.top() + 3
            and cursor.x() >= (
                screen.left() + screen.width() * 0.65
            )
        )

        over_dock = (
            self.dock.isVisible()
            and self.dock.geometry().contains(cursor)
        )

        over_panel = (
            self.panel.isVisible()
            and self.panel.geometry().contains(cursor)
        )

        if bottom_zone or over_dock:
            self.dock_leave_timer.stop()
            self.dock.show_dock()
            for button in self.dock.buttons:
                center = button.mapToGlobal(
                    QPoint(button.width() // 2, 0)
                ).x()
                button.set_magnification(abs(cursor.x() - center))
        elif self.dock.isVisible():
            for button in self.dock.buttons:
                button.set_magnification(1000)
            if not self.dock_leave_timer.isActive():
                self.dock_leave_timer.start(650)

        if top_zone or over_panel:
            self.panel_leave_timer.stop()
            self.panel.show_panel()
        elif self.panel.isVisible():
            if not self.panel_leave_timer.isActive():
                self.panel_leave_timer.start(650)


# ---------------------------------------------------------
# START WITH WINDOWS
# ---------------------------------------------------------

def install_startup_shortcut():
    try:
        os.makedirs(STARTUP_FOLDER, exist_ok=True)

        python_exe = sys.executable
        pythonw = os.path.join(
            os.path.dirname(python_exe), "pythonw.exe"
        )

        if os.path.exists(pythonw):
            python_exe = pythonw

        script_path = os.path.abspath(__file__)
        shortcut_path = os.path.join(
            STARTUP_FOLDER, "L-Dock.lnk"
        )

        def ps_quote(value):
            return value.replace("'", "''")

        ps_script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{ps_quote(shortcut_path)}'); "
            f"$s.TargetPath = '{ps_quote(python_exe)}'; "
            f"$s.Arguments = '\"{ps_quote(script_path)}\"'; "
            f"$s.WorkingDirectory = '{ps_quote(os.path.dirname(script_path))}'; "
            "$s.Save()"
        )

        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy", "Bypass",
                "-Command", ps_script
            ],
            capture_output=True,
            text=True,
            creationflags=getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            ),
            timeout=10
        )

        if result.returncode != 0:
            logger.warning(
                "Startup shortcut could not be created: %s",
                result.stderr.strip() or "PowerShell returned an error."
            )
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("Startup shortcut could not be created: %s", error)


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    dock = Dock()
    panel = SystemPanel()

    cursor_manager = CursorManager(dock, panel)

    # Keep references alive while the application runs.
    app.dock = dock
    app.panel = panel
    app.cursor_manager = cursor_manager

    install_startup_shortcut()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
