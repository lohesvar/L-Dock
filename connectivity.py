import subprocess


def run_command(arguments, timeout=12):
    result = subprocess.run(
        arguments,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=timeout,
        check=False,
    )
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def get_wifi_status():
    returncode, output, error = run_command(
        ["netsh", "wlan", "show", "interfaces"]
    )
    state = "Unknown"
    adapter = None
    ssid = None
    enabled = True

    if returncode != 0:
        return {
            "enabled": None,
            "adapter": None,
            "ssid": None,
            "networks": [],
            "error": error or output or "Wireless status unavailable.",
        }

    lower = output.lower()
    if "there is no wireless interface" in lower:
        return {
            "enabled": None,
            "adapter": None,
            "ssid": None,
            "networks": [],
            "error": "No wireless adapter was found.",
        }

    for line in output.splitlines():
        text = line.strip()
        if text.lower().startswith("name"):
            adapter = text.split(":", 1)[1].strip()
        elif text.lower().startswith("state"):
            state = text.split(":", 1)[1].strip()
        elif text.lower().startswith("ssid") and "bssid" not in text.lower():
            ssid = text.split(":", 1)[1].strip()

    enabled = "disconnected" not in state.lower() and "off" not in state.lower()

    _, network_output, network_error = run_command(
        ["netsh", "wlan", "show", "networks", "mode=bssid"]
    )
    networks = parse_wifi_networks(network_output)
    if network_error and not networks:
        error = network_error
    return {
        "enabled": enabled,
        "adapter": adapter,
        "ssid": ssid if ssid else None,
        "networks": networks,
        "error": None if networks or enabled else (error or None),
    }


def parse_wifi_networks(output):
    networks = []
    current = None
    for line in output.splitlines():
        text = line.strip()
        lower = text.lower()
        if lower.startswith("ssid"):
            if ":" in text:
                name = text.split(":", 1)[1].strip()
                if name and name != "N/A":
                    current = {"ssid": name, "signal": None, "security": "Unknown"}
                    networks.append(current)
        elif current and lower.startswith("authentication"):
            current["security"] = text.split(":", 1)[1].strip()
        elif current and lower.startswith("signal"):
            value = text.split(":", 1)[1].strip().replace("%", "")
            try:
                current["signal"] = int(value)
            except ValueError:
                current["signal"] = None
    unique = {}
    for network in networks:
        unique.setdefault(network["ssid"], network)
    return list(unique.values())


def set_wifi_enabled(adapter, enabled):
    if not adapter:
        return False, "A wireless adapter was not detected."
    action = "enabled" if enabled else "disabled"
    arguments = [
        "netsh", "interface", "set", "interface",
        f'name={adapter}', f"admin={action}",
    ]
    returncode, output, error = run_command(arguments)
    if returncode == 0:
        return True, "Wi-Fi " + action + "."
    return False, error or output or "Windows rejected the Wi-Fi change."


def connect_wifi(ssid, password=None):
    if password:
        return False, "Saved-profile connection is required for secure networks. Open Windows Wi-Fi settings to enter the password securely."
    returncode, output, error = run_command(
        ["netsh", "wlan", "connect", f"name={ssid}"]
    )
    if returncode == 0:
        return True, f"Connection requested for {ssid}."
    return False, error or output or f"Could not connect to {ssid}."


def get_bluetooth_status():
    returncode, output, error = run_command([
        "powershell.exe", "-NoProfile", "-Command",
        "Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | "
        "Select-Object FriendlyName,Status,InstanceId | "
        "ConvertTo-Json -Depth 2",
    ])
    if returncode != 0:
        return {"available": False, "enabled": None, "devices": [], "error": error or "Bluetooth status unavailable."}
    import json
    try:
        data = json.loads(output) if output else []
    except json.JSONDecodeError:
        data = []
    if isinstance(data, dict):
        data = [data]
    devices = [
        {
            "name": item.get("FriendlyName") or "Bluetooth device",
            "status": item.get("Status"),
            "instance_id": item.get("InstanceId"),
        }
        for item in data
        if isinstance(item, dict)
    ]
    if not devices:
        return {"available": False, "enabled": None, "devices": [], "error": "No Bluetooth devices or adapter were found."}
    enabled = any(item["status"] == "OK" for item in devices)
    return {"available": True, "enabled": enabled, "devices": devices, "error": None}


def set_bluetooth_enabled(enabled):
    action = "Enable-PnpDevice" if enabled else "Disable-PnpDevice"
    script = (
        "$devices = Get-PnpDevice -Class Bluetooth -ErrorAction Stop; "
        "if (-not $devices) { throw 'No Bluetooth adapter was found.' }; "
        f"$targets = $devices | Where-Object Status -NE 'Unknown'; "
        f"$targets | {action} -Confirm:$false -ErrorAction Stop"
    )
    returncode, output, error = run_command(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        timeout=20,
    )
    if returncode == 0:
        return True, "Bluetooth " + ("enabled" if enabled else "disabled") + "."
    return False, error or output or "Windows rejected the Bluetooth change."
