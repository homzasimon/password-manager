# 🔐 Password Manager

A local Python password manager with a desktop app, an interactive terminal, and a Chromium extension. One master passphrase opens a named vault. Websites, usernames, passwords, and notes are encrypted together before SQLite writes them to disk.

## Run the desktop app

Use Python 3.10 or newer. From the project directory on **Fedora or another Linux system**, run the following commands. Fedora provides Tk in the `python3-tkinter` package.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app gui
```

On **Windows** with the Python launcher, run these commands in PowerShell. Calling the virtual environment directly also works when PowerShell restricts activation scripts.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app gui
```

Choose **Create vault**, enter a vault name and confirm a master passphrase of at least 15 characters. Add an entry with its website, username, password and optional notes. The **Generate** button can produce a password with the character groups and length you choose. To use browser autofill later, enter the full HTTPS login URL, for example `https://accounts.example.com/login`.

**Keep your master passphrase.** Restoring an encrypted backup requires it. The default vault name is `personal`. Each local vault has its own encryption key and passphrase. Use **Lock** to clear the open screen immediately. The desktop app and interactive shell also lock after five minutes of inactivity by default.

## Terminal

The examples assume an active virtual environment. On Windows you can also substitute `.\.venv\Scripts\python.exe` for `python`. Running `python -m app` opens the interactive shell. `python app/main.py` starts the same program.

```bash
python -m app --vault work init
python -m app --vault work add
python -m app --vault work add --generate
python -m app --vault work search example
python -m app --vault work shell
python -m app generate --length 32 --no-symbols
python -m app strength
python -m app --help
```

| Command | What it does |
| --- | --- |
| `vaults`, `init`, `shell`, `gui` | List vaults, create one, or open either interface |
| `add`, `list`, `search QUERY` | Save an entry or find one by website or username |
| `show ID`, `show ID --reveal` | View the entry and optionally print its password |
| `edit ID`, `delete ID` | Update the selected login or confirm its deletion |
| `generate`, `strength` | Generate a password or estimate the strength of one you type |
| `backup FILE`, `restore FILE` | Export a portable encrypted snapshot or restore it under a new name |
| `sync URL`, `browser-install ID` | Connect an optional WebDAV file or register the browser extension |

`ID` can be a unique prefix of the ID printed by `list`. Generation supports `--no-lower`, `--no-upper`, `--no-digits`, and `--no-symbols`. Every enabled group occurs in the result. The strength rating is a local length and pattern heuristic. In the interactive shell, type `help`, `lock`, `unlock` or `exit`. Standalone vault commands prompt for the master password each time. `--reveal` and `generate` write a password to terminal output and its scrollback.

## Back up and restore

```bash
python -m app --vault work backup work-2026-11.pmvault
python -m app --vault restored-work restore work-2026-11.pmvault
```

A backup is one encrypted file you can copy to another device. Choose a new filename for export and an unused vault name for restore. The app verifies the passphrase and authenticated contents before creating the restored vault. The desktop app also includes **Back up** and **Restore backup**.

## Browser extension

1. Open `chrome://extensions`, `edge://extensions`, or the extensions page in Chromium. Enable **Developer mode**, choose **Load unpacked**, and select this project's `extension` directory.
2. Copy the displayed extension ID. From the project's virtual environment run the command below, replacing `EXTENSION_ID` with that ID. Use `--browser chromium` for Chromium or `--browser edge` for Edge.

   ```bash
   python -m app browser-install EXTENSION_ID --browser chrome
   ```

3. Open an HTTPS login page and click the extension. Enter the local vault name and master passphrase, select a matching account, and click **Fill login**. You submit the form yourself.

The extension talks to the local Python host through the browser's native messaging channel. Each unlock is scoped to the current HTTPS scheme, hostname and port. Subdomains are separate. Store internationalized hostnames in the ASCII form the browser uses, for example `https://xn--bcher-kva.example`. The extension skips ambiguous password forms, signup fields, embedded frames and forms that submit to another origin. Closing the popup ends its session. Moving the repository or virtual environment requires running `browser-install` again.

## Optional cloud synchronization

Use the direct **HTTPS WebDAV file URL** from your provider, such as a file in your Nextcloud WebDAV directory. Create the parent folder on the server first. The server must support strong ETags and conditional `PUT` requests. Use its WebDAV username and app password if required. The commands below prompt separately for WebDAV authentication and the vault master passphrase.

```bash
# On the device that already has the work vault
python -m app --vault work sync https://cloud.example.com/dav/work.pmvault --user simon

# On the second device, use an unused local vault name for the first download
python -m app --vault work-laptop sync https://cloud.example.com/dav/work.pmvault --user simon
```

Run the same `sync` command again after editing either copy. Sync uploads encrypted snapshots and merges independent entry changes, including deletions. If both copies changed the same entry differently, it stops and identifies the entry. Export both copies first. To inspect the remote version, download it under another unused local vault name. Once you choose a version, rerun the original sync with `--conflict local` or `--conflict remote`. This choice applies to every conflicting entry in that sync. Independent edits are merged either way. A server edit during upload causes a retryable conflict. A removed remote file is reported before any new upload.

## Configuration

Set environment variables in your shell or in `~/.password-manager/config.env`. An existing shell variable takes precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PM_HOME` | `~/.password-manager` | Local SQLite vault directory |
| `PM_VAULT` | `personal` | Default for the CLI and desktop app |
| `PM_TIMEOUT` | `300` | Inactivity timeout, in seconds, from 1 through 86400 |
| `PM_LOG_LEVEL` | `WARNING` | Console logging level. `INFO` records operation names without entry fields or master passwords |

## Implementation and tests

| Roadmap phase | Implementation |
| --- | --- |
| 1–3 · Setup, database, security | SQLite transactions, scrypt passphrase derivation, a random data key wrapped with AES-256-GCM, encrypted entries and automatic locking |
| 4–5 · Management and generation | Add, view, edit, delete, search, configurable random generation and local strength estimates |
| 6–8 · Interface, tests and polish | CLI arguments, an interactive shell, environment settings, operation logging, tests, Ruff, Black and a GitHub Actions workflow |
| 9 · Extended features | Portable encrypted backup and restore, named vaults, a Tk desktop app, a Chromium extension and optional WebDAV sync |

`app/` contains the Python application. `extension/` contains the browser popup and autofill logic. `tests/` covers database writes, tampering, idle locks, concurrent sessions, backup and restore, CLI and desktop flows, native messaging, browser form filling and HTTPS synchronization.

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest -q
python -m ruff check .
python -m black --check .
```

On headless Linux, run `xvfb-run -a python -m pytest -q` for the desktop test. The browser tests use the installed Playwright Chromium or the executable selected by `PM_TEST_CHROME`.

The vault format, size limit and security assumptions are documented in [docs/vault-format.md](docs/vault-format.md).

## License

[MIT License](LICENSE)
