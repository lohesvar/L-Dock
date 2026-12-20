# L-Dock

L-Dock is a lightweight Windows desktop utility with a macOS-inspired bottom application dock and a separate top-right system panel. It is built with Python and PySide6 and uses Windows APIs only for status and shell integration.

## Features

- Bottom-centred translucent dock with native Windows application icons
- Dedicated Windows Start launcher with searchable installed applications
- Customizable dock applications with persistent JSON configuration
- Smart activation of existing application windows
- Subtle icon magnification and running indicators
- Automatic show/hide behaviour and edge detection
- Comet, Visual Studio Code, File Explorer, Windows Settings, LibreOffice and Antigravity discovery
- Top-right Wi-Fi, Bluetooth, IST clock, battery and Settings controls
- Wi-Fi status/network scanning and adapter controls through Windows `netsh`
- Bluetooth hardware/device status and native Windows Settings integration
- Unified glassmorphism design system with electric-blue interaction accents
- Battery percentage from `GetSystemPowerStatus`
- Optional Windows startup shortcut
- Multi-monitor-aware positioning

## Requirements

- Windows 10 or Windows 11
- Python 3.11 or newer
- PySide6

## Installation

```powershell
git clone https://github.com/lohesvar/L-Dock.git
cd L-Dock
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

For a console-free development run on Windows:

```powershell
.\.venv\Scripts\pythonw.exe main.py
```

## Enable or disable startup

Startup changes are explicit; L-Dock does not modify Windows startup silently.

```powershell
python main.py --startup-enable
python main.py --startup-status
python main.py --startup-disable
```

The startup entry is a single `L-Dock.lnk` file in the current user's Startup folder. The command prefers `pythonw.exe` and records the project working directory. Moved or deleted virtual environments will require running `--startup-enable` again.

## System panel controls

- Wi-Fi displays adapter, connection and nearby network status. Radio changes use Windows networking commands and may require elevation.
- Bluetooth displays detected PnP Bluetooth devices. Device pairing uses supported Windows Bluetooth Settings; direct pairing can require elevation or a security prompt.
- Settings opens `ms-settings:`
- The clock shows Indian Standard Time
- The battery ring refreshes every five seconds

The Wi-Fi and Bluetooth popups link to native Windows Settings pages for operations that Windows does not expose safely or reliably to third-party applications.

## Dock customization

Use the plus (+) button in the top-right panel to:

- Search installed Start Menu applications
- Add or remove pinned applications
- Reorder applications
- Prevent duplicate pinned entries

Configuration is stored at:

```text
%APPDATA%\L-Dock\dock.json
```

Malformed or unreadable configuration falls back to the original six applications without deleting the file. Saved applications remain in the configuration even if they are temporarily missing.

## Close L-Dock

There is currently no tray menu. Close it with Task Manager, or use PowerShell:

```powershell
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
  Where-Object CommandLine -Match 'main\.py' |
  ForEach-Object { Stop-Process -Id $_.ProcessId }
```

Avoid terminating `explorer.exe`; L-Dock does not modify or replace the Windows shell.

## Development

```powershell
python -m compileall main.py l_dock_core.py
python -m unittest discover -s tests -v
```

No GUI framework or Windows API code is required for the pure logic tests.

## Troubleshooting

- If an app icon is not discovered, verify it has a `.lnk` in the user or all-users Start Menu or install it normally.
- If a shortcut launches incorrectly, move or remove stale shortcuts and restart L-Dock.
- If startup is missing after moving the project, run `--startup-enable` again.
- If the dock or panel is missing, move the cursor to the bottom centre or top-right edge of the active monitor.
- If battery information shows `--`, the device may be a desktop or the Windows battery API may be temporarily unavailable.
- L-Dock logs warnings to the console when started from `python`; startup runs through `pythonw.exe` and has no visible console.
- Dock popups keep the dock visible until they are closed. Press Escape or click outside a popup to dismiss it, then move the cursor away to resume normal dock auto-hide.

## Known limitations

- Explorer is intentionally not marked as a running dock application because it is the Windows desktop shell.
- Running indicators depend on Windows process names and may vary for some application versions.
- Application discovery uses Start Menu shortcuts and standard fallback locations; it does not perform an arbitrary system-wide executable search.
- Startup requires COM/PowerShell support to create a Windows shortcut.
- Existing-window activation depends on visible process windows and Windows foreground-activation policy.
- Wi-Fi password entry and Bluetooth pairing depend on native Windows security prompts and permissions.
- Tab-level browser selection is not available through generic Windows APIs.

## License

To be decided.
