# L-Dock Engineering Audit

## 2.0 upgrade status

The 2.0 implementation adds persistent dock configuration, searchable application discovery, a custom dock manager, window activation helpers, interactive Wi-Fi status and network controls, and Bluetooth hardware/device status controls. Native Settings remains the supported fallback for secure Wi-Fi credentials and Bluetooth pairing.

## Existing features

- Frameless macOS-inspired bottom dock with translucent glass styling
- Six application launch buttons and native/standard icons
- Dock magnification, running indicators and automatic edge visibility
- Separate top-right Wi-Fi, Bluetooth, clock, battery and Settings panel
- IST clock, battery API polling and Windows settings URI shortcuts
- Startup shortcut code and multi-monitor cursor detection

## Confirmed bugs

- Startup was silently enabled on every launch.
- A tasklist failure stopped the running-app timer permanently.
- Explorer was always eligible to appear running because `explorer.exe` is the desktop shell.
- Dock and panel placement used only the primary screen instead of the cursor's screen.
- `hide_dock()` and `hide_panel()` could allow an old hide animation to override a newer show request.
- Battery status treated a `255`/unknown percentage inconsistently and did not distinguish battery absence from an API result.
- Clock updated every second despite only requiring minute-level updates.
- Settings launches used a subprocess argument list instead of the Windows shell for URI handling.

## Potential bugs

- A stale shortcut could point to an uninstalled or moved application.
- Process-name-only running detection can miss renamed executables or alternate LibreOffice binaries.
- Startup shortcuts could become stale after moving or deleting a virtual environment.
- High-DPI or monitor changes could leave previously calculated panel positions stale.
- Rapid repeated launches could start the same application more than once.

## Performance concerns

- Tasklist polling ran through a subprocess every four seconds.
- Clock polling ran every second without a minute-level requirement.
- Cursor polling ran every 100 ms.
- Repeated animations and global timers could compete for state.

## Missing functionality

- Explicit startup enable/disable/status commands
- Automated tests for pure discovery, clock, battery and process logic
- Graceful startup configuration errors for the user
- A close/tray menu for the utility

## Recommended fixes and implemented fixes

- Separate startup configuration from normal launch and expose explicit CLI commands.
- Retain process polling after temporary query failures.
- Exclude Explorer from process-running indicators.
- Use the screen containing the cursor for panel placement and available screen geometry.
- Stop and disconnect competing animations safely.
- Centralize IST, battery, tasklist and shortcut helpers for testing.
- Increase cursor and clock intervals to low-overhead values.
- Add debouncing around application launches.
- Document installation, startup, closing and Windows troubleshooting.
