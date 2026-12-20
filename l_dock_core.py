import csv
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta


IST = timezone(timedelta(hours=5, minutes=30))

APP_SEARCH_NAMES = {
    "Comet": ["comet"],
    "Visual Studio Code": ["visual studio code", "vs code", "code"],
    "LibreOffice": ["libreoffice"],
    "Antigravity": ["antigravity"],
}

PROCESS_NAMES = {
    "Comet": {"comet.exe"},
    "Visual Studio Code": {"code.exe"},
    "Windows Settings": {"systemsettings.exe", "ms-settings.exe"},
    "LibreOffice": {"soffice.exe", "soffice.bin"},
    "Antigravity": {"antigravity.exe"},
}


def format_ist_clock(now=None):
    now = now or datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc).astimezone(IST)
    else:
        now = now.astimezone(IST)
    return now.strftime("%I:%M %p · %d %b")


def parse_battery_status(ac_line_status, battery_flag, battery_life_percent):
    if battery_life_percent is None:
        return None, False
    if battery_life_percent == 255 or battery_life_percent > 100:
        return None, bool(ac_line_status == 1 or battery_flag & 8)
    return int(battery_life_percent), bool(ac_line_status == 1 or battery_flag & 8)


def get_running_processes(tasklist_result):
    if tasklist_result is None:
        return set()
    processes = set()
    for row in csv.reader(tasklist_result.splitlines()):
        if row:
            processes.add(row[0].strip().casefold())
    return processes


def find_shortcut(app_name, roots):
    keywords = APP_SEARCH_NAMES.get(app_name, [app_name.lower()])
    matches = []

    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for current, directories, files in os.walk(root):
            directories[:] = [
                directory for directory in directories
                if directory.casefold() not
                in {"startup", "windows apps", "microsoft stores"}
            ]
            for filename in files:
                if not filename.lower().endswith(".lnk"):
                    continue
                full_path = os.path.join(current, filename)
                searchable = (filename + " " + current).casefold()
                if any(keyword.casefold() in searchable for keyword in keywords):
                    matches.append(full_path)

    if not matches:
        return None

    exact = [
        path for path in matches
        if os.path.splitext(os.path.basename(path))[0].casefold()
        == app_name.casefold()
    ]
    candidates = exact or [
        path for path in matches
        if "safe mode" not in os.path.basename(path).casefold()
    ]
    candidates = candidates or matches
    return sorted(candidates, key=str.casefold)[0]


def query_running_processes():
    result = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=3,
        check=False,
    )
    if result.returncode != 0:
        raise subprocess.SubprocessError(
            result.stderr.strip()
            or f"tasklist exited with code {result.returncode}"
        )
    return get_running_processes(result.stdout)


def startup_shortcut_path():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return os.path.join(
        appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup",
        "L-Dock.lnk",
    )


def build_startup_launch():
    python_exe = os.path.abspath(sys.executable)
    pythonw = os.path.join(os.path.dirname(python_exe), "pythonw.exe")
    if os.path.isfile(pythonw):
        python_exe = pythonw
    script_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "main.py")
    )
    return python_exe, script_path, os.path.dirname(script_path)
