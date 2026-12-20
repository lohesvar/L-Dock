from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget


SURFACE = {
    "background": QColor(18, 24, 38, 218),
    "background_alt": QColor(24, 31, 48, 232),
    "border": QColor(205, 225, 255, 46),
    "inner_highlight": QColor(255, 255, 255, 34),
    "shadow": QColor(2, 8, 18, 118),
    "text": QColor(245, 248, 255, 248),
    "muted_text": QColor(200, 210, 226, 210),
    "electric_blue": QColor(70, 166, 255, 255),
    "electric_blue_soft": QColor(70, 166, 255, 48),
    "success": QColor(88, 210, 160, 255),
    "warning": QColor(255, 192, 92, 255),
    "danger": QColor(255, 105, 105, 255),
    "disabled": QColor(150, 160, 175, 150),
}

GEOMETRY = {
    "radius_major": 20,
    "radius_control": 11,
    "radius_small": 8,
    "border_width": 1,
    "padding": 12,
    "icon_small": 28,
    "icon_standard": 30,
    "icon_magnified": 38,
    "spacing": 5,
}

MOTION = {
    "entrance_ms": 180,
    "exit_ms": 140,
    "hover_ms": 110,
    "pressed_ms": 80,
    "dock_entrance_ms": 160,
    "dock_exit_ms": 140,
    "launcher_entrance_ms": 190,
    "launcher_exit_ms": 140,
    "icon_ms": 120,
    "battery_ms": 220,
    "easing": QEasingCurve.OutCubic,
}

CONTROL_STYLESHEET = f"""
    QWidget#popupRoot {{
        background: rgba(18,24,38,218);
        border: {GEOMETRY["border_width"]}px solid rgba(205,225,255,46);
        border-radius: {GEOMETRY["radius_major"]}px;
    }}
    QLineEdit {{
        background: rgba(255,255,255,20);
        border: 1px solid rgba(205,225,255,38);
        border-radius: {GEOMETRY["radius_control"]}px;
        color: rgba(245,248,255,248);
        padding: 8px 10px;
        font-family: Segoe UI;
        font-size: 12px;
        selection-background-color: rgba(70,166,255,150);
    }}
    QLineEdit:focus {{
        border: 1px solid rgba(70,166,255,150);
        background: rgba(255,255,255,24);
    }}
    QLabel, QPushButton, QToolButton {{
        color: rgba(245,248,255,248);
        font-family: Segoe UI;
    }}
    QPushButton {{
        background: rgba(255,255,255,18);
        border: 1px solid rgba(205,225,255,34);
        border-radius: {GEOMETRY["radius_control"]}px;
        padding: 7px 10px;
    }}
    QPushButton:hover {{
        background: rgba(70,166,255,38);
        border: 1px solid rgba(70,166,255,110);
    }}
    QPushButton:pressed {{
        background: rgba(70,166,255,72);
        padding-top: 8px;
        padding-bottom: 6px;
    }}
    QPushButton:disabled {{
        color: rgba(150,160,175,150);
        background: rgba(255,255,255,8);
        border: 1px solid rgba(255,255,255,16);
    }}
    QToolButton {{
        background: transparent;
        border: none;
        border-radius: {GEOMETRY["radius_control"]}px;
        padding: 4px;
    }}
    QToolButton:hover {{
        background: rgba(70,166,255,38);
        border: 1px solid rgba(70,166,255,70);
    }}
    QToolButton:pressed {{
        background: rgba(70,166,255,70);
    }}
    QListWidget {{
        background: rgba(255,255,255,10);
        border: 1px solid rgba(205,225,255,28);
        border-radius: {GEOMETRY["radius_control"]}px;
        color: rgba(245,248,255,248);
        outline: none;
    }}
    QListWidget::item {{
        padding: 7px;
        border-radius: {GEOMETRY["radius_small"]}px;
    }}
    QListWidget::item:hover {{
        background: rgba(70,166,255,28);
    }}
    QListWidget::item:selected {{
        background: rgba(70,166,255,70);
        color: white;
        border: 1px solid rgba(70,166,255,120);
    }}
"""


class TransitionController:
    def __init__(self):
        self._animations = {}

    def _interrupt(self, widget):
        animations = self._animations.pop(widget, [])
        for animation in animations:
            try:
                animation.stop()
            except RuntimeError:
                pass
        self._animations.pop(widget, None)

    def fade_and_scale(self, widget, showing, anchor=None, on_finished=None):
        self._interrupt(widget)
        if showing:
            widget.show()
            widget.raise_()

        duration = MOTION["entrance_ms"] if showing else MOTION["exit_ms"]
        start_opacity = 0.0 if showing else 1.0
        end_opacity = 1.0 if showing else 0.0

        opacity = QPropertyAnimation(widget, b"windowOpacity", widget)
        opacity.setDuration(duration)
        opacity.setEasingCurve(MOTION["easing"])
        opacity.setStartValue(start_opacity)
        opacity.setEndValue(end_opacity)

        geometry = widget.geometry()
        if showing:
            scale = 0.97
            scaled_width = int(geometry.width() * scale)
            scaled_height = int(geometry.height() * scale)
            start_geometry = QRect(
                geometry.x() + (geometry.width() - scaled_width) // 2,
                geometry.y() + (geometry.height() - scaled_height) // 2,
                scaled_width,
                scaled_height,
            )
            geometry_animation = QPropertyAnimation(widget, b"geometry", widget)
            geometry_animation.setDuration(duration)
            geometry_animation.setEasingCurve(MOTION["easing"])
            geometry_animation.setStartValue(start_geometry)
            geometry_animation.setEndValue(geometry)
            geometry_animation.start()
        else:
            scale = 0.97
            scaled_width = int(geometry.width() * scale)
            scaled_height = int(geometry.height() * scale)
            end_geometry = QRect(
                geometry.x() + (geometry.width() - scaled_width) // 2,
                geometry.y() + (geometry.height() - scaled_height) // 2,
                scaled_width,
                scaled_height,
            )
            geometry_animation = QPropertyAnimation(widget, b"geometry", widget)
            geometry_animation.setDuration(duration)
            geometry_animation.setEasingCurve(MOTION["easing"])
            geometry_animation.setStartValue(geometry)
            geometry_animation.setEndValue(end_geometry)
            geometry_animation.start()

        if on_finished is not None:
            opacity.finished.connect(on_finished)
        if geometry_animation is not None:
            self._animations[widget] = [opacity, geometry_animation]
        else:
            self._animations[widget] = [opacity]
        opacity.start()
        return opacity

    def animate_start_launcher(self, widget, showing, final_geometry,
                               origin_x, on_finished=None):
        self._interrupt(widget)
        if showing:
            widget.show()
            widget.raise_()

        duration = (
            MOTION["launcher_entrance_ms"]
            if showing else MOTION["launcher_exit_ms"]
        )
        current_geometry = widget.geometry()
        current_opacity = widget.windowOpacity()
        if current_opacity < 0.0:
            current_opacity = 1.0

        if showing:
            scale = 0.97
            width = int(final_geometry.width() * scale)
            height = int(final_geometry.height() * scale)
            start_geometry = QRect(
                origin_x - width // 2,
                final_geometry.y() + 7,
                width,
                height,
            )
            start_geometry = QRect(
                max(start_geometry.x(), final_geometry.x()),
                start_geometry.y(),
                width,
                height,
            )
            start_opacity = 0.0
            end_opacity = 1.0
            end_geometry = final_geometry
        else:
            scale = 0.97
            width = int(final_geometry.width() * scale)
            height = int(final_geometry.height() * scale)
            end_geometry = QRect(
                origin_x - width // 2,
                final_geometry.y() + 7,
                width,
                height,
            )
            start_opacity = current_opacity
            end_opacity = 0.0

        opacity = QPropertyAnimation(widget, b"windowOpacity", widget)
        opacity.setDuration(duration)
        opacity.setEasingCurve(MOTION["easing"])
        opacity.setStartValue(start_opacity)
        opacity.setEndValue(end_opacity)

        geometry_animation = QPropertyAnimation(widget, b"geometry", widget)
        geometry_animation.setDuration(duration)
        geometry_animation.setEasingCurve(MOTION["easing"])
        geometry_animation.setStartValue(
            start_geometry if showing else current_geometry
        )
        geometry_animation.setEndValue(
            end_geometry if showing else end_geometry
        )

        if on_finished is not None:
            opacity.finished.connect(on_finished)

        self._animations[widget] = [opacity, geometry_animation]
        geometry_animation.start()
        opacity.start()
        return opacity


TRANSITIONS = TransitionController()

