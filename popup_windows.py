import os
import subprocess
from PySide6.QtCore import (
    Qt, QRect, QThread, Signal, QSize, QFileInfo,
    QPropertyAnimation, QEasingCurve, QTimer,
)
from PySide6.QtGui import QColor, QPainter, QCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QScrollArea,
    QGridLayout, QPushButton, QLabel, QToolButton, QFileIconProvider,
    QStyle,
)
from interactive_windows import INTERACTIVE_WINDOWS
from glass_design import (
    CONTROL_STYLESHEET,
    GEOMETRY,
    SURFACE,
    TRANSITIONS,
)


GLASS_STYLE = CONTROL_STYLESHEET


def start_menu_roots():
    appdata = os.environ.get("APPDATA", "")
    programdata = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    return [
        os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(programdata, "Microsoft", "Windows", "Start Menu", "Programs"),
    ]


def discover_shortcuts():
    applications = {}
    for root in start_menu_roots():
        if not os.path.isdir(root):
            continue
        for current, directories, files in os.walk(root):
            directories[:] = [
                directory for directory in directories
                if directory.casefold() not in {"startup", "windows apps"}
            ]
            for filename in files:
                if not filename.lower().endswith(".lnk"):
                    continue
                name = os.path.splitext(filename)[0].strip()
                if not name or "safe mode" in name.casefold():
                    continue
                path = os.path.join(current, filename)
                key = name.casefold()
                if key not in applications:
                    applications[key] = {"name": name, "launch": path}
    return sorted(applications.values(), key=lambda item: item["name"].casefold())


def launch_target(target):
    if not target:
        raise OSError("No launch target was provided.")
    if target.casefold().startswith("ms-"):
        os.startfile(target)
    elif os.path.exists(target):
        os.startfile(target)
    else:
        subprocess.Popen(
            ["explorer.exe", target],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


class GlassPopup(QWidget):
    def __init__(self, width=420, height=500):
        super().__init__()
        self.setObjectName("popupRoot")
        self.setWindowFlags(
            Qt.Popup |
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(width, height)
        self.setStyleSheet(GLASS_STYLE)
        self._closing = False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        super().keyPressEvent(event)

    def showEvent(self, event):
        INTERACTIVE_WINDOWS.register(self)
        super().showEvent(event)

    def hideEvent(self, event):
        INTERACTIVE_WINDOWS.unregister(self)
        super().hideEvent(event)

    def closeEvent(self, event):
        INTERACTIVE_WINDOWS.unregister(self)
        worker = getattr(self, "worker", None)
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
        if self._closing:
            super().closeEvent(event)
            return
        event.ignore()
        self.request_close()

    def close(self):
        self.request_close()

    def request_close(self):
        if self._closing:
            return
        self._closing = True

        def finish_close():
            INTERACTIVE_WINDOWS.unregister(self)
            QWidget.hide(self)
            self._closing = False
            self.setWindowOpacity(0.0)

        TRANSITIONS.fade_and_scale(
            self,
            False,
            on_finished=finish_close,
        )

    def reopen_near(self, widget, side="bottom"):
        if self._closing:
            self._closing = False
        INTERACTIVE_WINDOWS.register(self)
        self.place_near(widget, side)

    def place_near(self, widget, side="bottom"):
        cursor = QCursor.pos()
        screen = __import__("PySide6.QtWidgets").QtWidgets.QApplication.screenAt(cursor)
        if screen is None:
            screen = __import__("PySide6.QtWidgets").QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        if widget is not None:
            anchor = widget.mapToGlobal(widget.rect().center())
        else:
            anchor = cursor
        x = min(
            max(geometry.left() + 8, anchor.x() - self.width() // 2),
            geometry.right() - self.width() - 8,
        )
        if side == "bottom":
            y = anchor.y() - self.height() - 12
            if y < geometry.top() + 8:
                y = geometry.top() + 8
        else:
            y = anchor.y() + 12
            if y + self.height() > geometry.bottom() - 8:
                y = geometry.bottom() - self.height() - 8
        self.move(x, y)
        TRANSITIONS.fade_and_scale(self, True)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(*SURFACE["border"].getRgb()))
        painter.setBrush(SURFACE["background"])
        rect = QRect(1, 1, self.width() - 2, self.height() - 2)
        painter.drawRoundedRect(
            rect,
            GEOMETRY["radius_major"],
            GEOMETRY["radius_major"],
        )
        painter.setPen(QColor(*SURFACE["inner_highlight"].getRgb()))
        painter.drawLine(18, 3, self.width() - 18, 3)
        painter.end()


class AppGridPopup(GlassPopup):
    def __init__(self, title, callback, width=430, height=520):
        super().__init__(width, height)
        self.callback = callback
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(14, 12, 14, 12)
        self.layout.setSpacing(8)
        heading = QLabel(title)
        heading.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search applications")
        self.search.textChanged.connect(self.refresh)
        self.layout.addWidget(heading)
        self.layout.addWidget(self.search)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")
        self.grid_host = QWidget()
        self.grid_host.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(8)
        self.scroll.setWidget(self.grid_host)
        self.layout.addWidget(self.scroll)
        self.items = discover_shortcuts()
        self.refresh()

    def refresh(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        term = self.search.text().casefold()
        filtered = [
            item for item in self.items
            if term in item["name"].casefold()
        ]
        provider = QFileIconProvider()
        for index, item in enumerate(filtered):
            button = QToolButton()
            button.setAutoRaise(True)
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(38, 38))
            button.setFixedSize(92, 82)
            button.setText(item["name"])
            target = item["launch"]
            if os.path.isfile(target):
                button.setIcon(provider.icon(QFileInfo(target)))
            else:
                button.setIcon(self.style().standardIcon(QStyle.SP_ComputerIcon))
            button.clicked.connect(
                lambda _checked=False, value=item: self.callback(value)
            )
            row, column = divmod(index, 4)
            self.grid.addWidget(button, row, column)


class StartLauncher(AppGridPopup):
    def __init__(self):
        super().__init__("Applications", lambda item: self.launch_item(item))

    def place_near(self, widget, side="bottom"):
        cursor = QCursor.pos()
        screen = __import__("PySide6.QtWidgets").QtWidgets.QApplication.screenAt(cursor)
        if screen is None:
            screen = __import__("PySide6.QtWidgets").QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        anchor = widget.mapToGlobal(widget.rect().center())
        x = min(
            max(geometry.left() + 8, anchor.x() - self.width() // 2),
            geometry.right() - self.width() - 8,
        )
        y = max(
            geometry.top() + 8,
            anchor.y() - self.height() - 12,
        )
        final_geometry = QRect(
            x,
            y,
            self.width(),
            self.height(),
        )
        self._final_geometry = final_geometry
        self._start_anchor_x = anchor.x()
        self.move(x, y)
        TRANSITIONS.animate_start_launcher(
            self,
            True,
            final_geometry,
            anchor.x(),
        )

    def request_close(self):
        if self._closing:
            return
        self._closing = True

        def finish_close():
            INTERACTIVE_WINDOWS.unregister(self)
            QWidget.hide(self)
            self._closing = False
            self.setWindowOpacity(0.0)

        final_geometry = getattr(
            self,
            "_final_geometry",
            self.geometry(),
        )
        anchor_x = getattr(
            self,
            "_start_anchor_x",
            final_geometry.center().x(),
        )
        TRANSITIONS.animate_start_launcher(
            self,
            False,
            final_geometry,
            anchor_x,
            on_finished=finish_close,
        )

    def launch_item(self, item):
        try:
            launch_target(item["launch"])
        except (OSError, subprocess.SubprocessError) as error:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Could not launch application", str(error))
        self.close()


class ConnectivityWorker(QThread):
    finished_status = Signal(object)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        try:
            self.finished_status.emit(self.function())
        except Exception as error:
            self.finished_status.emit({"error": str(error)})


class WiFiPopup(GlassPopup):
    def __init__(self):
        super().__init__(400, 460)
        self.worker = None
        self.status = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        title = QLabel("Wi-Fi")
        title.setStyleSheet("font-size: 13px; font-weight: 600")
        heading.addWidget(title)
        heading.addStretch()
        self.toggle = QPushButton("Toggle")
        self.toggle.clicked.connect(self.toggle_wifi)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_status)
        heading.addWidget(refresh)
        heading.addWidget(self.toggle)
        layout.addLayout(heading)
        self.summary = QLabel("Checking Wi-Fi...")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.network_list = QWidget()
        self.network_list.setStyleSheet("background: transparent")
        self.network_layout = QVBoxLayout(self.network_list)
        self.network_layout.setContentsMargins(0, 0, 0, 0)
        self.network_layout.setSpacing(4)
        layout.addWidget(self.network_list, 1)
        settings = QPushButton("Open Windows Wi-Fi Settings")
        settings.clicked.connect(
            lambda: launch_target("ms-settings:network-wifi")
        )
        layout.addWidget(settings)
        QTimer.singleShot(100, self.refresh_status)

    def refresh_status(self):
        from connectivity import get_wifi_status
        self.run_worker(get_wifi_status)

    def run_worker(self, function):
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = ConnectivityWorker(function)
        self.worker.finished_status.connect(self.apply_status)
        self.worker.finished_status.connect(self.worker.deleteLater)
        self.worker.start()

    def apply_status(self, status):
        self.status = status
        if status.get("connection_message") is not None:
            self.summary.setText(status["connection_message"])
            QTimer.singleShot(800, self.refresh_status)
            return
        if status.get("changed") is not None:
            self.summary.setText(status.get("message") or "Wi-Fi update completed.")
            self.toggle.setEnabled(True)
            QTimer.singleShot(800, self.refresh_status)
            return
        if status.get("error") and status.get("enabled") is None:
            self.summary.setText(status["error"])
            self.toggle.setEnabled(False)
            self.clear_networks()
            return
        enabled = status.get("enabled")
        self.toggle.setEnabled(status.get("adapter") is not None)
        self.toggle.setText("Turn Off" if enabled else "Turn On")
        connected = status.get("ssid")
        summary = "Wi-Fi is on"
        if enabled is False:
            summary = "Wi-Fi is off"
        elif enabled is None:
            summary = "Wi-Fi status unavailable"
        if connected:
            summary += f"\nConnected to: {connected}"
        if status.get("adapter"):
            summary += f"\nAdapter: {status['adapter']}"
        self.summary.setText(summary)
        networks = status.get("networks", [])
        self.clear_networks()
        if not networks:
            empty = QLabel("No networks returned by Windows.")
            empty.setWordWrap(True)
            self.network_layout.addWidget(empty)
        else:
            for network in networks:
                signal = network.get("signal")
                signal_text = f"{signal}% signal" if signal is not None else "Signal unknown"
                button = QPushButton(
                    f"{network['ssid']}  ·  {signal_text}  ·  "
                    f"{network.get('security', 'Unknown')}"
                )
                button.clicked.connect(
                    lambda _checked=False, item=network: self.connect_network(item)
                )
                self.network_layout.addWidget(button)
            self.network_layout.addStretch()

    def clear_networks(self):
        while self.network_layout.count():
            item = self.network_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def connect_network(self, network):
        security = network.get("security", "").casefold()
        open_security = (
            "open" in security
            or "none" in security
        )
        if not open_security:
            self.summary.setText(
                f"{network['ssid']} is protected. Use Windows Wi-Fi Settings "
                "to enter the password through the supported credential prompt."
            )
            launch_target("ms-settings:network-wifi")
            return
        from connectivity import connect_wifi
        self.summary.setText(f"Connecting to {network['ssid']}...")
        def connect_and_report():
            success, message = connect_wifi(network["ssid"])
            return {"connection_message": message,
                    "error": None if success else message,
                    "enabled": None,
                    "adapter": self.status.get("adapter") if self.status else None}
        self.run_worker(connect_and_report)

    def toggle_wifi(self):
        if not self.status:
            return
        enabled = self.status.get("enabled")
        adapter = self.status.get("adapter")
        if not adapter:
            self.summary.setText("A wireless adapter was not detected.")
            return
        from connectivity import set_wifi_enabled
        def set_and_report():
            success, message = set_wifi_enabled(adapter, not enabled)
            return {"changed": success, "error": None if success else message,
                    "enabled": None, "adapter": adapter, "networks": [],
                    "message": message}
        self.run_worker(set_and_report)
        self.toggle.setEnabled(False)


class BluetoothPopup(GlassPopup):
    def __init__(self):
        super().__init__(420, 440)
        self.worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        title = QLabel("Bluetooth")
        title.setStyleSheet("font-size: 13px; font-weight: 600")
        heading.addWidget(title)
        heading.addStretch()
        self.toggle = QPushButton("Toggle")
        self.toggle.clicked.connect(self.toggle_bluetooth)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_status)
        heading.addWidget(self.toggle)
        heading.addWidget(refresh)
        layout.addLayout(heading)
        self.summary = QLabel("Checking Bluetooth...")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.device_list = QLabel("")
        self.device_list.setWordWrap(True)
        self.device_list.setAlignment(Qt.AlignTop)
        layout.addWidget(self.device_list, 1)
        settings = QPushButton("Open Windows Bluetooth Settings")
        settings.clicked.connect(
            lambda: launch_target("ms-settings:bluetooth")
        )
        layout.addWidget(settings)
        QTimer.singleShot(100, self.refresh_status)

    def refresh_status(self):
        from connectivity import get_bluetooth_status
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = ConnectivityWorker(get_bluetooth_status)
        self.worker.finished_status.connect(self.apply_status)
        self.worker.finished_status.connect(self.worker.deleteLater)
        self.worker.start()

    def apply_status(self, status):
        if status.get("error"):
            self.summary.setText(status["error"])
            self.device_list.setText(
                "Pairing and discovery are available in Windows Bluetooth Settings."
            )
            return
        enabled = status.get("enabled")
        self.summary.setText(
            "Bluetooth is on" if enabled
            else "Bluetooth adapter is unavailable or disabled"
        )
        devices = status.get("devices", [])
        if not devices:
            self.device_list.setText("No Bluetooth devices were found.")
        else:
            self.device_list.setText("\n".join(
                f"{device['name']} · {device['status']}"
                for device in devices
            ))

    def toggle_bluetooth(self):
        from connectivity import set_bluetooth_enabled
        enabled = self.summary.text() == "Bluetooth is on"
        def set_and_report():
            success, message = set_bluetooth_enabled(not enabled)
            return {"changed": success, "error": None if success else message,
                    "message": message}
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = ConnectivityWorker(set_and_report)
        self.worker.finished_status.connect(
            lambda status: self.summary.setText(status.get("message") or "Bluetooth update completed.")
        )
        self.worker.finished_status.connect(self.worker.deleteLater)
        self.worker.start()


class AppManagerPopup(GlassPopup):
    def __init__(self, apps, on_change):
        super().__init__(520, 560)
        self.apps = [dict(app) if isinstance(app, dict) else {"name": app, "launch": app} for app in apps]
        self.on_change = on_change
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        heading = QLabel("Dock Applications")
        heading.setStyleSheet("font-size: 13px; font-weight: 600")
        layout.addWidget(heading)

        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget { background: rgba(255,255,255,12);"
            " border: 1px solid rgba(255,255,255,24);"
            " border-radius: 10px; color: white; }"
            " QListWidget::item { padding: 7px; }"
        )
        layout.addWidget(self.list, 1)
        self.refresh_pinned()

        controls = QHBoxLayout()
        up = QPushButton("Move Up")
        up.clicked.connect(lambda: self.move_item(-1))
        down = QPushButton("Move Down")
        down.clicked.connect(lambda: self.move_item(1))
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_selected)
        controls.addWidget(up)
        controls.addWidget(down)
        controls.addWidget(remove)
        layout.addLayout(controls)

        search = QLineEdit()
        search.setPlaceholderText("Search installed applications")
        layout.addWidget(search)
        self.available = discover_shortcuts()
        self.available_list = QListWidget()
        self.available_list.setFixedHeight(150)
        self.available_list.setStyleSheet(
            "QListWidget { background: rgba(255,255,255,10);"
            " border: 1px solid rgba(255,255,255,20);"
            " border-radius: 8px; color: white; }"
        )
        layout.addWidget(self.available_list)
        search.textChanged.connect(
            lambda text: self.refresh_available(text)
        )
        self.refresh_available("")
        add = QPushButton("Add Selected")
        add.clicked.connect(self.add_selected)
        layout.addWidget(add)

    def refresh_pinned(self):
        self.list.clear()
        for app in self.apps:
            self.list.addItem(app["name"])

    def refresh_available(self, text):
        self.available_list.clear()
        term = text.casefold()
        pinned_names = {app["name"].casefold() for app in self.apps}
        for app in self.available:
            if term in app["name"].casefold() and app["name"].casefold() not in pinned_names:
                self.available_list.addItem(app["name"])

    def move_item(self, offset):
        row = self.list.currentRow()
        target = row + offset
        if row < 0 or target < 0 or target >= len(self.apps):
            return
        self.apps[row], self.apps[target] = self.apps[target], self.apps[row]
        self.refresh_pinned()
        self.list.setCurrentRow(target)
        self.on_change(self.apps)

    def remove_selected(self):
        row = self.list.currentRow()
        if row < 0:
            return
        self.apps.pop(row)
        self.refresh_pinned()
        self.refresh_available("")
        self.on_change(self.apps)

    def add_selected(self):
        row = self.available_list.currentRow()
        if row < 0:
            return
        name = self.available_list.currentItem().text()
        app = next(
            (item for item in self.available if item["name"] == name),
            None,
        )
        if app is None:
            return
        if any(item["name"].casefold() == app["name"].casefold() for item in self.apps):
            return
        self.apps.append(dict(app))
        self.refresh_pinned()
        self.refresh_available("")
        self.on_change(self.apps)
