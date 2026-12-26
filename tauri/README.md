# Studio Modular (Tauri 2 / Windows x64)

Experimental coexistence with Electron; not a replacement release yet. The same FastAPI
application, HTML renderers, skills and project schema remain in use.

## Component layout

- Core: embedded Python, FastAPI/HTTP/Pillow/QR.
- Media: one explicit FFmpeg + FFprobe distribution, without ImageIO's redundant binary.
- Renderer: Playwright Python and driver only; use Edge/Chrome already installed.
- Transcription: Faster-Whisper and its dependencies (optional, recommended).
- Chromium: a dedicated browser fallback (optional).
- Import tools: existing authorized-media integration dependencies (optional).

Installations live under the Tauri local-app-data directory in content-addressed
component folders. The bundled manifest contains a SHA-256 and compressed byte size
for every archive. A bad download is rejected before extraction, old component versions
are not deleted, and a staging directory is used until installation succeeds.
The setup screen lets the user select optional packages and later reopen the manager
from Conexão. There is no arbitrary URL or path supplied to the downloader.

For an offline or PR artifact install, copy the six ZIP files next to each other into
`%LOCALAPPDATA%\com.alemdaletra.studio.modular\packages`. The same hash validation
applies. The PR installer cannot download packages from GitHub until a matching release
is published. Install with the Windows setup, then select components. No Python or Node
installation is needed on the user's PC.

## Build / validation

The Tauri Modular Windows Actions workflow builds the modules, bundles the NSIS installer,
runs Python/JS tests and HTML renderer tests, then smoke-tests the installed executable
twice while checking persistent data. The size report separates the installer and each
module. A manual workflow dispatch on main with publish=true publishes an experimental
`tauri-v6.0.0` release; it never overwrites Electron releases. The version must be bumped
in both Cargo.toml and tauri.conf.json for the next release.

For local Windows builds: Python 3.12 x64, Node 22, Rust stable, MSVC C++ build tools,
WebView2 and PowerShell are required. Run `tauri/build-modules.ps1` and then
`npx --yes @tauri-apps/cli@2 build --ci --bundles nsis` from the tauri directory.

## Existing data and security

Close Electron before running Modular. Both editions are separate installers; the modular
launcher searches known Electron user-data directories before using a new directory.
It preserves the data and models folders and reads/writes the same Windows DPAPI credential
format; the Windows test must pass before promoting the release. The loopback server uses
a one-time bootstrap ticket to establish an HttpOnly session cookie, keeps the Electron
header-based authentication, and preserves the separate mobile listener and pairing.
Mobile never gains access to native settings routes. Native commands verify the current
window origin. Do not use both desktop editions simultaneously.

The modular release currently opens the GitHub Releases page to check for updates.
A signed automatic updater requires a maintained signing key and release policy and is
not configured yet. Packages are independently versioned by digest; old packages can be
cleaned manually after verifying the new installation. No web/GitHub Pages variant is
introduced by this change.
