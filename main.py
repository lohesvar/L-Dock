
import argparse
import logging
import os
import sys
import ctypes
import subprocess
from datetime import datetime
import time

from PySide6.QtCore import (
    Qt, QSize, QRect, QRectF, QTimer, QPropertyAnimation,
    QEasingCurve, QPoint, QFileInfo, QVariantAnimation
)
from PySide6.QtGui import (
    QCursor, QPainter, QColor, QPen, QFont, QPainterPath,
    QPixmap, QIcon
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QHBoxLayout, QLabel,
    QToolButton, QFileIconProvider, QStyle
)

from l_dock_core import (
    APP_SEARCH_NAMES,
    IST,
    PROCESS_NAMES,
    build_startup_launch,
    find_shortcut as core_find_shortcut,
    format_ist_clock,
    parse_battery_status,
    query_running_processes,
    startup_shortcut_path,
)
from app_windows import enumerate_application_windows, activate_window
from dock_config import load_dock_config, save_dock_config
from popup_windows import (
    StartLauncher,
    AppManagerPopup,
    WiFiPopup,
    BluetoothPopup,
)
from interactive_windows import INTERACTIVE_WINDOWS
from glass_design import (
    GEOMETRY,
    SURFACE,
    CONTROL_STYLESHEET,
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

DOCK_WIDTH = 374
DOCK_HEIGHT = 62

PANEL_WIDTH = 430
PANEL_HEIGHT = 52

def get_cursor_screen():
    cursor = QCursor.pos()
    screen = QApplication.screenAt(cursor)
    return screen or QApplication.primaryScreen()


def create_windows_icon():
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(235, 240, 255))
    painter.drawRect(3, 4, 11, 10)
    painter.drawRect(17, 4, 12, 10)
    painter.drawRect(3, 17, 11, 11)
    painter.drawRect(17, 17, 12, 11)
    painter.end()
    return QIcon(pixmap)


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
    search_roots = (
        USER_START_MENU,
        COMMON_START_MENU,
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop"),
    )
    return core_find_shortcut(app_name, search_roots)


def find_executable(candidates):
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return None


def get_app_path(app_name):
    if app_name == "File Explorer":
        return r"C:\Windows\explorer.exe"

    if app_name == "Windows Settings":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        systemsettings = os.path.join(
            windir, "System32", "SystemSettings.exe"
        )
        return systemsettings if os.path.isfile(systemsettings) else None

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
        previous = window._animation
        try:
            previous.finished.disconnect()
        except (RuntimeError, TypeError):
            pass
        if previous.state() == QPropertyAnimation.Running:
            previous.stop()

    if showing:
        window.show()
        window.raise_()

    animation = QPropertyAnimation(window, b"geometry")
    animation.setDuration(
        160 if showing else 140
    )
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
        self.normal_size = GEOMETRY["icon_standard"]
        self.current_size = GEOMETRY["icon_standard"]
        self.max_size = GEOMETRY["icon_magnified"]
        self.running = False
        self._magnification_animation = None

        self.setFixedSize(44, 48)
        self.setCursor(Qt.PointingHandCursor)
        self.setIcon(icon)
        self.setIconSize(QSize(30, 30))
        self.clicked.connect(callback)
        self.setToolTip(name)
        self.setStyleSheet("""
            QToolButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 11px;
            }
            QToolButton:hover {
                background: rgba(70,166,255,34);
                border: 1px solid rgba(70,166,255,72);
            }
            QToolButton:pressed {
                background: rgba(70,166,255,62);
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
        if size == self.current_size:
            return

        if self._magnification_animation is not None:
            self._magnification_animation.stop()

        animation = QVariantAnimation(self)
        animation.setDuration(100)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.setStartValue(self.current_size)
        animation.setEndValue(size)
        animation.valueChanged.connect(
            lambda value: self.setIconSize(
                QSize(int(value), int(value))
            )
        )

        def update_current():
            self.current_size = size

        animation.finished.connect(update_current)
        self._magnification_animation = animation
        animation.start()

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
        self._launch_times = {}
        self.config = load_dock_config()
        self.start_launcher = None

        self.setMouseTracking(True)

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(8, 5, 8, 5)
        self.layout.setSpacing(3)
        self.rebuild_dock()

        self.place_at_bottom()
        self.hide()

        self.running_timer = QTimer(self)
        self.running_timer.timeout.connect(self.update_running_apps)
        self.running_timer.start(4000)

    def rebuild_dock(self):
        for button in self.buttons:
            self.layout.removeWidget(button)
            button.deleteLater()
        self.buttons = []
        self.app_paths = {}

        provider = QFileIconProvider()

        apps = self.config.get("apps", [])
        for entry in apps:
            if isinstance(entry, str):
                app_name = entry
                path = get_app_path(app_name)
            else:
                app_name = entry["name"]
                path = entry["launch"]
                if not os.path.isfile(path):
                    path = get_app_path(app_name)
            self.app_paths[app_name] = path
            if path and os.path.isfile(path):
                icon = provider.icon(QFileInfo(path))
            else:
                icon = self.style().standardIcon(QStyle.SP_ComputerIcon)
            button = DockButton(
                app_name,
                icon,
                lambda _checked=False, n=app_name: self.launch_app(n),
            )
            self.buttons.append(button)
            self.layout.addWidget(button)

        start_button = DockButton(
            "Windows Start",
            create_windows_icon(),
            lambda _checked=False: self.open_start_launcher(),
        )
        start_button.setToolTip("Windows Start")
        self.layout.addWidget(start_button)
        self.buttons.append(start_button)

    def open_start_launcher(self):
        start_button = next(
            (
                button for button in self.buttons
                if button.app_name == "Windows Start"
            ),
            None,
        )
        if start_button is None:
            start_button = self
        if self.start_launcher is not None:
            self.start_launcher.reopen_near(start_button)
            return
        self.start_launcher = StartLauncher()
        self.start_launcher.place_near(start_button)

    def place_at_bottom(self):
        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + geometry.height() - self.height() - 12
        self.move(x, y)

    def show_dock(self):
        animation = getattr(self, "_animation", None)
        if self.isVisible() and (
            animation is None
            or animation.state() != QPropertyAnimation.Running
            or getattr(self, "_animation_showing", False)
        ):
            return

        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + geometry.height() - self.height() - 12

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

        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + geometry.height() - self.height() + 8

        target = QRect(x, y, self.width(), self.height())
        animate_window(self, target, False)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        painter.setPen(SURFACE["border"])
        painter.setBrush(SURFACE["background"])
        painter.drawRoundedRect(
            rect,
            GEOMETRY["radius_major"],
            GEOMETRY["radius_major"],
        )
        painter.setPen(SURFACE["inner_highlight"])
        painter.drawLine(20, 3, self.width() - 20, 3)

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
        now = time.monotonic()
        if now - self._launch_times.get(app_name, 0) < 1.0:
            return
        self._launch_times[app_name] = now

        names = PROCESS_NAMES.get(app_name)
        if names is None and path:
            basename = os.path.splitext(os.path.basename(path))[0].casefold()
            names = {basename + ".exe"}
        if app_name == "File Explorer":
            names = {"explorer.exe"}

        if names:
            windows = enumerate_application_windows(names)
            if windows:
                activate_window(windows[0][0])
                return

        try:
            if app_name == "Windows Settings":
                os.startfile("ms-settings:")
            elif path and os.path.exists(path):
                os.startfile(path)
            elif app_name == "File Explorer":
                os.startfile("explorer.exe")
            else:
                logger.warning("Could not find an executable or shortcut for %s.", app_name)
        except OSError as error:
            logger.error("Could not launch %s: %s", app_name, error)

    def update_running_apps(self):
        try:
            for button in self.buttons:
                if button.app_name in ("Windows Start", "File Explorer"):
                    button.running = False
                else:
                    names = PROCESS_NAMES.get(button.app_name)
                    if names is None:
                        path = self.app_paths.get(button.app_name)
                        if path:
                            stem = os.path.splitext(os.path.basename(path))[0]
                            names = {stem + ".exe"}
                    button.running = bool(
                        names and enumerate_application_windows(names)
                    )
                button.update()
        except (AttributeError, OSError) as error:
            logger.warning("Running application windows could not be checked: %s", error)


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
        elif self.icon_type == "plus":
            painter.setPen(
                QPen(QColor(245, 245, 250), 2,
                     Qt.SolidLine, Qt.RoundCap)
            )
            painter.drawLine(14, 8, 14, 24)
            painter.drawLine(6, 16, 22, 16)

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
                self.percentage, self.charging = parse_battery_status(
                    status.ACLineStatus,
                    status.BatteryFlag,
                    status.BatteryLifePercent,
                )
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

    def __init__(self, dock=None):
        super().__init__()
        self.dock = dock
        self.wifi_popup = None
        self.bluetooth_popup = None
        self.app_manager = None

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
            self.open_wifi
        )
        self.wifi.setToolTip("Wi-Fi")

        self.bluetooth = SystemButton(
            "bluetooth",
            self.open_bluetooth
        )
        self.bluetooth.setToolTip("Bluetooth")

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

        self.plus = SystemButton(
            "plus",
            self.open_app_manager,
        )
        self.plus.setToolTip("Customize dock applications")

        self.settings = SystemButton(
            "settings",
            lambda: self.open_settings("ms-settings:")
        )
        self.settings.setToolTip("Windows Settings")

        layout.addWidget(self.wifi)
        layout.addWidget(self.bluetooth)
        layout.addSpacing(4)
        layout.addWidget(self.clock, 1)
        layout.addSpacing(4)
        layout.addWidget(self.battery)
        layout.addWidget(self.plus)
        layout.addWidget(self.settings)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(30000)

        self.update_clock()
        self.place_at_top()
        self.hide()

    def update_clock(self):
        self.clock.setText(format_ist_clock(datetime.now(IST)))

    def place_at_top(self):
        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + geometry.width() - self.width() - 14
        y = geometry.y() + 10
        self.move(x, y)

    def show_panel(self):
        animation = getattr(self, "_animation", None)
        if self.isVisible() and (
            animation is None
            or animation.state() != QPropertyAnimation.Running
            or getattr(self, "_animation_showing", False)
        ):
            return

        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + geometry.width() - self.width() - 14
        y = geometry.y() + 10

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

        screen = get_cursor_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + geometry.width() - self.width() - 14
        y = geometry.y() - self.height() - 8

        target = QRect(x, y, self.width(), self.height())
        animate_window(self, target, False)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        painter.setPen(SURFACE["border"])
        painter.setBrush(SURFACE["background"])
        painter.drawRoundedRect(
            rect,
            GEOMETRY["radius_major"],
            GEOMETRY["radius_major"],
        )
        painter.setPen(SURFACE["inner_highlight"])
        painter.drawLine(18, 3, self.width() - 18, 3)

        painter.end()

    @staticmethod
    def open_settings(uri):
        try:
            os.startfile(uri)
        except OSError as error:
            logger.error("Could not open Windows Settings: %s", error)

    def open_wifi(self):
        if self.wifi_popup is not None:
            self.wifi_popup.close()
        self.wifi_popup = WiFiPopup()
        self.wifi_popup.place_near(self.wifi, "bottom")
        self.wifi_popup.show()

    def open_bluetooth(self):
        if self.bluetooth_popup is not None:
            self.bluetooth_popup.close()
        self.bluetooth_popup = BluetoothPopup()
        self.bluetooth_popup.place_near(self.bluetooth, "bottom")
        self.bluetooth_popup.show()

    def open_app_manager(self):
        if self.dock is None:
            return
        if self.app_manager is not None:
            self.app_manager.close()
        self.app_manager = AppManagerPopup(
            self.dock.config.get("apps", []),
            self.save_dock_apps,
        )
        self.app_manager.place_near(self.plus, "bottom")
        self.app_manager.show()

    def save_dock_apps(self, apps):
        if not apps:
            return
        clean = []
        seen = set()
        for app in apps:
            name = app["name"].strip()
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                clean.append(app)
        self.dock.config = {"version": 1, "apps": clean}
        try:
            save_dock_config(clean)
        except OSError as error:
            logger.error("Could not save dock configuration: %s", error)
        self.dock.rebuild_dock()


# ---------------------------------------------------------
# CURSOR EDGE DETECTION
# ---------------------------------------------------------

class CursorManager:

    def __init__(self, dock, panel):
        self.dock = dock
        self.panel = panel

        self.timer = QTimer(dock)
        self.timer.timeout.connect(self.check_cursor)
        self.timer.start(150)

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
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor)
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()

        bottom_zone = (
            cursor.y() >= geometry.bottom() - 3
            and geometry.left() + geometry.width() * 0.30
            <= cursor.x()
            <= geometry.left() + geometry.width() * 0.70
        )

        top_zone = (
            cursor.y() <= geometry.top() + 3
            and cursor.x() >= geometry.left() + geometry.width() * 0.65
        )

        over_dock = (
            self.dock.isVisible()
            and self.dock.geometry().contains(cursor)
        )

        over_panel = (
            self.panel.isVisible()
            and self.panel.geometry().contains(cursor)
        )

        over_popup = INTERACTIVE_WINDOWS.contains(cursor)
        popup_open = INTERACTIVE_WINDOWS.count() > 0

        if bottom_zone or over_dock or over_popup or popup_open:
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

        if top_zone or over_panel or popup_open:
            self.panel_leave_timer.stop()
            self.panel.show_panel()
        elif self.panel.isVisible():
            if not self.panel_leave_timer.isActive():
                self.panel_leave_timer.start(650)


# ---------------------------------------------------------
# START WITH WINDOWS
# ---------------------------------------------------------

def install_startup_shortcut():
    shortcut_path = startup_shortcut_path()
    if not shortcut_path:
        raise RuntimeError("APPDATA is unavailable; cannot configure startup.")

    os.makedirs(os.path.dirname(shortcut_path), exist_ok=True)
    python_exe, script_path, working_directory = build_startup_launch()

    def ps_quote(value):
        return value.replace("'", "''")

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{ps_quote(shortcut_path)}'); "
        f"$s.TargetPath = '{ps_quote(python_exe)}'; "
        f"$s.Arguments = '\"{ps_quote(script_path)}\"'; "
        f"$s.WorkingDirectory = '{ps_quote(working_directory)}'; "
        "$s.WindowStyle = 7; "
        "$s.Save()"
    )

    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-Command", ps_script,
        ],
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=10,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip() or "PowerShell returned an error."
        )
    return shortcut_path


def remove_startup_shortcut():
    shortcut_path = startup_shortcut_path()
    if shortcut_path and os.path.isfile(shortcut_path):
        os.remove(shortcut_path)
        return True
    return False


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="L-Dock Windows desktop dock")
    startup_group = parser.add_mutually_exclusive_group()
    startup_group.add_argument(
        "--startup-enable",
        action="store_true",
        help="Create the L-Dock startup shortcut and exit.",
    )
    startup_group.add_argument(
        "--startup-disable",
        action="store_true",
        help="Remove the L-Dock startup shortcut and exit.",
    )
    startup_group.add_argument(
        "--startup-status",
        action="store_true",
        help="Report whether the L-Dock startup shortcut exists and exit.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.startup_status:
        shortcut_path = startup_shortcut_path()
        enabled = bool(shortcut_path and os.path.isfile(shortcut_path))
        print(f"L-Dock startup: {'enabled' if enabled else 'disabled'}")
        if shortcut_path:
            print(shortcut_path)
        return 0

    if args.startup_enable:
        try:
            print(f"Startup enabled: {install_startup_shortcut()}")
            return 0
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            print(f"L-Dock startup could not be enabled: {error}", file=sys.stderr)
            return 1

    if args.startup_disable:
        try:
            if remove_startup_shortcut():
                print("Startup disabled.")
            else:
                print("Startup was already disabled.")
            return 0
        except OSError as error:
            print(f"L-Dock startup could not be disabled: {error}", file=sys.stderr)
            return 1

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    dock = Dock()
    panel = SystemPanel(dock)

    cursor_manager = CursorManager(dock, panel)

    # Keep references alive while the application runs.
    app.dock = dock
    app.panel = panel
    app.cursor_manager = cursor_manager

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
