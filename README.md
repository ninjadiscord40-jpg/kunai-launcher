# Kunai Launcher

A Windows launcher for a PUBG Mobile cyber café. One window that sets the screen and
GameLoop resolution to the iPad-style view, starts the game, and opens a free shared
PUBG account inside the emulator.

## What it does

- **Game path.** Picked once in Settings and saved; the launcher starts `PUBGMobile.exe`
  from it. When no path is saved it looks in the Tencent registry and the usual install
  locations.
- **Perspective (width / height / FPS).** Three fields and an Apply button. It changes the
  Windows display mode, creates the custom resolution through NVAPI when the driver does
  not have it yet, and writes the same width and height into GameLoop's registry
  (`VMResWidth` / `VMResHeight`) so the in-game view matches. When the game closes, the
  screen returns to the base mode; **Restore** does it by hand. Scaling needs the app
  running as administrator.
- **Open account.** Claims a free account from Supabase, signs into PUBG inside the emulator
  over adb, sends a heartbeat every minute, and releases the account when it closes. When
  no free accounts are left it says so.
- **Gate line.** Watches the game window and shows whether the game is running and back at
  the base resolution.
- **Settings.** Gated by the key in `key.txt`. Once unlocked it lists every account with its
  state (free / in use on which station) and can add, edit and delete accounts.
- **Interface.** Tkinter only, no third-party runtime packages. Uses the Cairo font when it
  is present in `assets/fonts/`.

## Folder layout

```
kunai_launcher.py      the UI: colours, fonts, placement. Buttons call into core/.
core/config.py         keys, file paths, settings.json / accounts.json / key.txt helpers
core/engine.py         wires everything: apply perspective, launch, open and close account
core/game.py           finds and starts the game / emulator
core/pubg_res.py       the perspective tool: Windows display mode, GameLoop registry, restore
core/nvpanel.py        opens the NVIDIA panel when a resolution is missing on the machine
core/adb.py            sign-in steps inside the emulator (taps as screen ratios)
core/adb_boot.py       finds the right adb and waits for the emulator to show up
core/taps.py           tap coordinates, editable from settings\taps.json without a rebuild
core/supabase.py       account state over REST (urllib only)
accounts_sql.sql       the Supabase functions: check_key, list_accounts, add/update/delete
assets/                background.png, splash.gif, icon.ico (optional) and fonts/
tests/                 unit tests and UI smoke tests
build.bat              builds dist\KunaiLauncher.exe
run.bat                runs the source
```

## Build

Needs Python 3 on the machine.

```
build.bat
```

`build.bat` finds `py` (or `python`), installs PyInstaller, builds one file with
`--uac-admin` so the exe always asks for administrator (NVAPI custom resolutions need it),
and copies `assets\` and `tools\` into `dist\` for you. The same thing by hand:

```
py -m pip install --upgrade pyinstaller
py -m PyInstaller --noconsole --onefile --uac-admin --name KunaiLauncher kunai_launcher.py
```

The adb binaries and tools live in `tools/` beside the exe; the launcher checks GameLoop's folder first, then `tools/adb.exe` beside the exe.

After a build:

```
dist\KunaiLauncher.exe
dist\assets\            copied from the project (images, fonts)
dist\tools\             copied from the project (adb)
dist\key.txt            created on first run if missing
dist\settings\          created on first run
```

Editing the `.py` files does not change an existing exe: run `run.bat` to see changes
straight away, then build again.

## Where things live at runtime

Everything sits next to the exe:

| File | What it holds |
| --- | --- |
| `key.txt` | the key that unlocks the accounts page |
| `settings\settings.json` | game path, base mode, width, height, FPS, quality |
| `settings\accounts.json` | accounts added by hand (local copy) |
| `settings\taps.json` | tap coordinates, created on first run |
| `settings\errors.txt` | any error, written here |

## Configuration

`core/config.py`, at the top:

```python
SUPABASE_URL = "https://YOUR-PROJECT-REF.supabase.co"
SUPABASE_ANON_KEY = "YOUR-SUPABASE-ANON-KEY"
CAFE_KEY = "YOUR-CAFE-KEY"
```

These are placeholders. The real values live in `core/config.py` on the machine that runs
the launcher and are deliberately not in this repository. The cafe key is checked server
side: `pubg_settings.key_hash` holds its SHA-256, and `check_key` accepts the hash or the
plain key.

`accounts_sql.sql` is run once in the Supabase SQL Editor and is safe to run again. It
defines `check_key`, `list_accounts`, `add_account`, `update_account` and `delete_account`
over the real `pubg_accounts` columns (`id`, `email`, `password`, `is_active`, `claimed_by`,
`claimed_at`, `last_heartbeat`, `last_used_at`). `claim_account`, `heartbeat` and
`release_account` already exist and are untouched.

## Fonts

`assets/fonts/` holds the Cairo font the interface uses (`Cairo-Regular.ttf` and
`Cairo-Bold.ttf`). The launcher registers what it finds there for the program only, and
falls back to the system font when the folder is empty.

## Assets

`assets/background.png`, `assets/splash.gif` and `assets/icon.ico` are optional. If they are
missing the app runs with a plain dark theme.

## Notes

- No account lists, account passwords, Supabase keys or service keys are in this
  repository.
- GameLoop itself is set by hand: Processor 4, 4096 MB, discrete graphics.
- Only Windows-side tweaks; the game files are never modified.
