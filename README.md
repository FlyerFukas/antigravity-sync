# Antigravity Sync

<p align="center">
  <img src=".github/kapak.png" alt="Diagram: two computers exchange chats, projects and settings through one shared folder" width="100%">
</p>

<p align="center"><b>Keep two Google Antigravity accounts or computers in step: chats, projects, skills and settings, in both directions.</b></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0b2545" alt="license: MIT"></a>
  <a href="agsync.py"><img src="https://img.shields.io/badge/Python-3.9%2B-3776AB" alt="Python: 3.9%2B"></a>
  <a href="agsync.py"><img src="https://img.shields.io/badge/dependencies-none-2e7d32" alt="dependencies: none"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> · <a href="#what-gets-synced">What gets synced</a> · <a href="#before-you-sync">Before you sync</a> · <a href="README.tr.md">Türkçe</a>
</p>


If you use Antigravity with two accounts, or on a laptop and a desktop, each one has its own chats and settings. This script merges them through a folder both can reach, such as OneDrive, Google Drive, Dropbox or a USB stick.

## Quick start

On the first computer:

```bash
git clone https://github.com/FlyerFukas/antigravity-sync.git
cd antigravity-sync
python agsync.py --deneme      # preview: shows what would change, touches nothing
python agsync.py               # pick the shared folder, then sync
```

On Windows you can double-click `Esle.bat` instead.

On the second computer, open the `AntigravitySync` folder inside your shared folder and run `python agsync.py` there. The script copies itself into it.

## What gets synced

| From | What |
|---|---|
| `~/.gemini` | Conversations, artifacts, knowledge, scratch projects, skills, settings |
| `~/.agents` | Installed agent skills |
| `~/.antigravity`, `~/.antigravity-ide` | Extensions |
| App data folders | Editor settings, keybindings, snippets |

Caches and build folders such as `node_modules` are skipped.

## How it avoids losing work

- Conversation lists from both sides are merged row by row, so neither replaces the other.
- Open databases are copied with SQLite's own backup call.
- If Antigravity is running, the script closes it before writing and opens it again afterwards.
- A file that is replaced or deleted goes to a trash folder and stays there for 30 days.

## Before you sync

Project files can contain secrets: `.env` and `.git` are copied too. Use a shared folder that only you can open. Login files (`oauth_creds.json`, `google_accounts.json`) are copied only if you say yes; `--kimlik-yok` keeps the two logins apart.

This is an independent tool and is not made by Google. Back up before the first run.

## Options

| Flag | What it does |
|---|---|
| `-n`, `--deneme` | Preview only |
| `--hub PATH` | Set the shared folder |
| `--kimlik`, `--kimlik-yok` | Copy the login files, or leave them out |
| `--izle 300` | Sync again every 300 seconds |
| `-p gemini` | Sync one profile only |
| `--derleme` | Include `node_modules` and `.venv` |
| `-y`, `--evet` | Accept the suggested answers |
| `--kurulum` | Run the setup again |

The messages on screen are in Turkish.

## Licence

[MIT](LICENSE)
