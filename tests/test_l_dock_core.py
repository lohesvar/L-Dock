import os
import tempfile
import unittest
from datetime import datetime, timezone

from l_dock_core import (
    find_shortcut,
    format_ist_clock,
    get_running_processes,
    parse_battery_status,
    startup_shortcut_path,
)
from dock_config import (
    DEFAULT_APPS,
    load_dock_config,
    save_dock_config,
)
from connectivity import parse_wifi_networks
from interactive_windows import InteractiveWindowRegistry
from glass_design import (
    GEOMETRY,
    SURFACE,
    CONTROL_STYLESHEET,
)


class LDockCoreTests(unittest.TestCase):
    def test_unified_glass_design_constants(self):
        self.assertGreater(GEOMETRY["radius_major"], GEOMETRY["radius_control"])
        self.assertIn("70,166,255", CONTROL_STYLESHEET)
        self.assertTrue(SURFACE["electric_blue"].blue() > 200)

    def test_animation_targets_are_responsive(self):
        from glass_design import MOTION
        self.assertLessEqual(MOTION["dock_entrance_ms"], 180)
        self.assertLessEqual(MOTION["dock_exit_ms"], 160)
        self.assertLessEqual(MOTION["launcher_entrance_ms"], 220)
        self.assertLessEqual(MOTION["launcher_exit_ms"], 170)
        self.assertGreater(MOTION["launcher_entrance_ms"], MOTION["launcher_exit_ms"])

    def test_popup_registry_tracks_multiple_windows(self):
        class FakeWindow:
            def __init__(self, visible=True):
                self.visible = visible
            def isVisible(self):
                return self.visible
        registry = InteractiveWindowRegistry()
        first = FakeWindow()
        second = FakeWindow()
        registry.register(first)
        registry.register(second)
        self.assertEqual(registry.count(), 2)
        registry.unregister(first)
        self.assertEqual(registry.count(), 1)
        second.visible = False
        self.assertEqual(registry.count(), 0)

    def test_ist_clock_format(self):
        utc = datetime(2026, 12, 20, 8, 28, tzinfo=timezone.utc)
        self.assertEqual(format_ist_clock(utc), "01:58 PM · 20 Dec")

    def test_battery_level_and_charging(self):
        self.assertEqual(parse_battery_status(1, 0, 42), (42, True))
        self.assertEqual(parse_battery_status(0, 8, 12), (12, True))

    def test_unknown_battery_level(self):
        self.assertEqual(parse_battery_status(0, 128, 255), (None, False))
        self.assertEqual(parse_battery_status(1, 8, 255), (None, True))

    def test_tasklist_parser_is_case_insensitive(self):
        csv_text = '"code.exe","123","Console","1","12,345 K"\r\n"explorer.exe","456","RDP","1","20,000 K"\r\n'
        processes = get_running_processes(csv_text)
        self.assertIn("code.exe", processes)
        self.assertIn("explorer.exe", processes)

    def test_shortcut_discovery_prefers_exact_name(self):
        with tempfile.TemporaryDirectory() as directory:
            exact = os.path.join(directory, "Visual Studio Code.lnk")
            similar = os.path.join(directory, "Visual Studio Code Insiders.lnk")
            open(exact, "wb").close()
            open(similar, "wb").close()
            self.assertEqual(
                find_shortcut("Visual Studio Code", (directory,)),
                exact,
            )

    def test_missing_shortcut_returns_none(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(find_shortcut("Antigravity", (directory,)))

    def test_startup_shortcut_uses_appdata(self):
        previous = os.environ.get("APPDATA")
        os.environ["APPDATA"] = os.path.join("C:", "Users", "Test", "AppData", "Roaming")
        try:
            path = startup_shortcut_path()
            self.assertTrue(path.endswith(os.path.join("Startup", "L-Dock.lnk")))
        finally:
            if previous is None:
                os.environ.pop("APPDATA", None)
            else:
                os.environ["APPDATA"] = previous

    def test_default_dock_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "dock.json")
            config = load_dock_config(path)
            self.assertEqual(config["apps"], DEFAULT_APPS)

    def test_save_and_restore_dock_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "dock.json")
            apps = [
                {"name": "Comet", "launch": r"C:\Comet.lnk"},
                {"name": "Visual Studio Code", "launch": r"C:\Code.lnk"},
            ]
            save_dock_config(apps, path)
            restored = load_dock_config(path)
            self.assertEqual(restored["apps"], apps)

    def test_malformed_dock_config_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "dock.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{malformed")
            config = load_dock_config(path)
            self.assertEqual(config["apps"], DEFAULT_APPS)
            self.assertTrue(os.path.isfile(path))

    def test_wifi_network_parser(self):
        output = (
            "SSID 1 : Home Network\n"
            "    Authentication         : WPA2-Personal\n"
            "    Signal                 : 82%\n"
            "SSID 2 : Office\n"
            "    Authentication         : WPA3-Personal\n"
            "    Signal                 : 55%\n"
        )
        networks = parse_wifi_networks(output)
        self.assertEqual(networks[0]["ssid"], "Home Network")
        self.assertEqual(networks[0]["signal"], 82)
        self.assertEqual(networks[1]["security"], "WPA3-Personal")


if __name__ == "__main__":
    unittest.main()
