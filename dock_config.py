import json
import os


DEFAULT_APPS = [
    "Comet",
    "Visual Studio Code",
    "File Explorer",
    "Windows Settings",
    "LibreOffice",
    "Antigravity",
]


def config_path(appdata=None):
    appdata = appdata or os.environ.get("APPDATA")
    if not appdata:
        return None
    return os.path.join(appdata, "L-Dock", "dock.json")


def load_dock_config(path=None):
    path = path or config_path()
    if not path or not os.path.isfile(path):
        return {"version": 1, "apps": list(DEFAULT_APPS)}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        apps = data.get("apps") if isinstance(data, dict) else None
        if not isinstance(apps, list):
            return {"version": 1, "apps": list(DEFAULT_APPS)}
        clean = []
        for app in apps:
            if isinstance(app, str):
                name = app.strip()
                if name:
                    clean.append(name)
            elif isinstance(app, dict):
                name = str(app.get("name", "")).strip()
                launch = str(app.get("launch", "")).strip()
                if name and launch:
                    clean.append(app)
        if not clean:
            return {"version": 1, "apps": list(DEFAULT_APPS)}
        return {"version": 1, "apps": clean}
    except (OSError, json.JSONDecodeError, TypeError):
        return {"version": 1, "apps": list(DEFAULT_APPS)}


def save_dock_config(apps, path=None):
    path = path or config_path()
    if not path:
        raise OSError("APPDATA is unavailable.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump({"version": 1, "apps": apps}, handle, indent=2)
    os.replace(temporary, path)
    return path
