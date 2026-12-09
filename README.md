# Antigravity Sync (`agsync`)

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib%20only)-brightgreen.svg)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#)

**End-to-end bidirectional synchronization tool for Google Antigravity IDE / Agent accounts.**  
Seamlessly sync conversations, artifacts (`brain/`), skills, MCP configs, extensions, code projects (`scratch/`), editor settings, and hidden dotfiles (`.env`, `.git`, etc.) across multiple accounts or machines — using **only the Python standard library**.

> **Türkçe Özet:** İki farklı Antigravity hesabı veya bilgisayarı arasında tüm konuşmaları, kod projelerini, skill'leri, eklentileri, ayarları ve gizli dosyaları (`.env`, `.git` vb.) **çift yönlü (birbirini tamamlayacak şekilde)** eşleyen, ek kurulum gerektirmeyen Python aracı.

---

## How It Works / Nasıl Çalışır

```text
  [ Account 1 / PC 1 ]  ⇄  [ Shared Hub Folder ]  ⇄  [ Account 2 / PC 2 ]
                           (OneDrive / Google Drive
                            Dropbox / USB / Network /
                            C:\Users\Public)
```

`agsync.py` performs **3-way bidirectional synchronization** using per-machine local state tracking:

- **Mutual completion:** Files added or updated on Account 1 flow to Account 2, and files from Account 2 flow back to Account 1.
- **SQLite WAL-safe snapshots:** Active conversation databases (`conversations/*.db`) are copied safely via Python's `sqlite3.Connection.backup()` API so uncommitted WAL data is never lost or corrupted.
- **Row-level SQLite merging:** `conversation_summaries.db` (including FTS5 search index) and `state.vscdb` are **merged row-by-row** instead of overwritten — conversations from both accounts appear together.
- **Safe app lifecycle handling:** Detects if Antigravity is running before writing local files, gracefully closes it, syncs, and relaunches it automatically.
- **30-day Trash safety net:** Overwritten or deleted files are never permanently destroyed; they are moved to `%LOCALAPPDATA%/agsync/trash/<timestamp>/`.
- **Self-propagating hub:** Running `agsync.py` copies itself and `Esle.bat` into your Hub folder so you can immediately run it on your second account/machine.

---

## What Gets Synced / Neler Eşlenir?

| Profile | Path | Contents |
|---|---|---|
| `gemini` | `~/.gemini` | Conversations (`conversations/*.db`), `brain/` artifacts & transcripts, `knowledge/`, `scratch/` projects, `skills/`, `GEMINI.md`, `settings.json`, `projects.json`, plugins, `.env`, `.git` |
| `agents` | `~/.agents` | Installed agent skills (`SKILL.md` collections) |
| `antigravity-home` | `~/.antigravity` | Installed extensions & `argv.json` |
| `antigravity-ide-home` | `~/.antigravity-ide` | IDE extensions & `argv.json` |
| `app-antigravity-user` | `%APPDATA%/Antigravity/User` | Editor settings, keybindings, snippets, `globalStorage/state.vscdb`, `workspaceStorage` |
| `app-antigravity-ide-user` | `%APPDATA%/Antigravity IDE/User` | IDE user settings & storage |
| `app-gemini` | `%APPDATA%/gemini` | Gemini app configuration |

> **Automatically excluded to prevent corruption:** Machine-specific runtime caches (`cache/`, `daemon/`, `presence/`, `crashes/`, `installation_id`, `*.db-wal`, `*.db-shm`) and build artifacts (`node_modules`, `.venv`, `__pycache__` — optional via `--derleme`).  
> **Identity files (`oauth_creds.json`, `google_accounts.json`):** Prompted during first setup. Choose **No (`--kimlik-yok`)** to keep two separate Google logins while merging all code & conversations, or **Yes (`--kimlik`)** to mirror the same login too.

---

## Quick Start / Hızlı Başlangıç

### 1. Clone the repository
```bash
git clone https://github.com/FlyerFukas/antigravity-sync.git
cd antigravity-sync
```

### 2. Run on Account 1
- **Windows:** Double-click `Esle.bat` (or run `python agsync.py`)
- **macOS / Linux:**
  ```bash
  python3 agsync.py
  ```
- Follow the 2-step setup wizard to pick your shared Hub folder (OneDrive, Google Drive, Dropbox, USB, network share, or `C:\Users\Public`).

### 3. Run on Account 2
Open the shared `AntigravitySync` hub folder on your second account/machine and double-click `Esle.bat` (or run `python agsync.py`). Both accounts are now merged bidirectionally!

---

## CLI Options / Komut Satırı Seçenekleri

| Flag | Description |
|---|---|
| `-n`, `--deneme` | Dry-run mode: preview all actions without modifying any files |
| `--kurulum` | Re-run the interactive setup wizard (change hub or options) |
| `--hub <PATH>` | Specify the shared hub folder path directly |
| `--kimlik` | Include account auth/token files (`oauth_creds.json`, `google_accounts.json`) |
| `--kimlik-yok` | Keep each account's own Google login separate (recommended for 2 distinct accounts) |
| `--derleme` | Also sync `node_modules`, `.venv`, and `__pycache__` |
| `-y`, `--evet` | Non-interactive mode (accept defaults automatically) |
| `--izle <SEC>` | Watch mode: sync periodically every `<SEC>` seconds |
| `-p`, `--profil <NAME>` | Sync only specific profile(s), e.g. `-p gemini -p agents` |
| `--version` | Show version number |

### Examples
```powershell
# Preview changes without modifying anything
python agsync.py --deneme

# Sync two separate Google accounts (keep logins independent, sync all code & chats)
python agsync.py --kimlik-yok

# Auto-sync every 5 minutes in the background
python agsync.py --izle 300
```

---

## Requirements
- **Python 3.9+** (standard library only — `pip install` not needed)
- Windows, macOS, or Linux

## License
MIT License — see [LICENSE](LICENSE) for details.
