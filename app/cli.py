import argparse
import getpass
import os
import shlex
import sys
import warnings
from dataclasses import replace
from pathlib import Path

from .generator import generate, strength
from .manager import Vault
from .models import Entry
from .sync import WebDAV, download_new, synchronize
from .utils import VaultError, configure_logging, load_config, vault_names, vault_path


def secret(prompt: str) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning:
            raise VaultError(
                "A terminal that can hide password input is required."
            ) from None


def new_master() -> str:
    master = secret("New master password (15+ characters): ")
    if master != secret("Confirm master password: "):
        raise VaultError("The master passwords did not match.")
    return master


def visible(text: str) -> str:
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)


def entry_commands(sub) -> None:
    sub.add_parser("list", help="List entry IDs, websites and usernames")
    sub.add_parser("search", help="Search websites and usernames").add_argument("query")
    add = sub.add_parser("add", help="Save a login")
    add.add_argument(
        "--generate", action="store_true", help="Use a random 24-character password"
    )
    show = sub.add_parser("show", help="Inspect a single entry")
    show.add_argument("id", help="Full ID or unique prefix")
    show.add_argument("--reveal", action="store_true", help="Print the saved password")
    for action in ("edit", "delete"):
        sub.add_parser(action, help=f"{action.capitalize()} an entry").add_argument(
            "id"
        )
    sub.add_parser("backup", help="Write a new encrypted backup").add_argument(
        "file", type=Path
    )
    gen = sub.add_parser("generate", help="Print a random password")
    gen.add_argument("--length", type=int, default=24)
    for group in ("lower", "upper", "digits", "symbols"):
        gen.add_argument("--no-" + group, dest=group, action="store_false")
    sub.add_parser(
        "strength", help="Estimate the strength of a password entered privately"
    )


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="password-manager", description="Manage local encrypted password vaults."
    )
    root.add_argument(
        "--vault",
        default=os.environ.get("PM_VAULT", "personal"),
        help="Vault name (default: personal or PM_VAULT)",
    )
    sub = root.add_subparsers(dest="command")
    entry_commands(sub)
    sub.add_parser("init", help="Create a new named vault")
    sub.add_parser("shell", help="Open the interactive vault shell (default)")
    sub.add_parser("gui", help="Open the desktop app")
    sub.add_parser("vaults", help="List local vault names")
    sub.add_parser(
        "restore", help="Restore an encrypted backup into a new vault"
    ).add_argument("file", type=Path)
    sync = sub.add_parser("sync", help="Synchronize with an HTTPS/WebDAV file")
    sync.add_argument("url")
    sync.add_argument("--user", help="WebDAV username; prompts for its password")
    sync.add_argument(
        "--conflict",
        choices=("stop", "local", "remote"),
        default="stop",
        help="Resolve entries changed on both devices",
    )
    install = sub.add_parser(
        "browser-install", help="Register the browser extension's native host"
    )
    install.add_argument("extension_id")
    install.add_argument(
        "--browser", choices=("chrome", "chromium", "edge"), default="chrome"
    )
    return root


def list_entries(vault: Vault, query: str = "") -> None:
    entries = vault.entries(query)
    if not entries:
        print(
            "No matching entries."
            if query
            else "The vault is empty. Use add to save a login."
        )
    for entry in entries:
        print(f"{entry.id}  {visible(entry.website)}  {visible(entry.username)}")


def edit_field(label: str, current: str, *, clearable: bool = False) -> str:
    value = input(f"{label} [{visible(current)}]: ")
    if clearable and value == "-":
        return ""
    return value or current


def run_entry(args: argparse.Namespace, vault: Vault) -> None:
    vault.session.key()
    action = args.command
    if action in ("list", "search"):
        list_entries(vault, getattr(args, "query", ""))
    elif action == "add":
        website, username = input("Website: "), input("Username: ")
        password = generate() if args.generate else secret("Password: ")
        entry = Entry.new(website, username, password, input("Notes (optional): "))
        vault.change(None, entry)
        print("Saved", entry.id)
    elif action == "backup":
        vault.backup(args.file)
        print("Encrypted backup written.")
    else:
        entry = vault.find(args.id)
        if action == "show":
            print("Website:", visible(entry.website))
            print("Username:", visible(entry.username))
            print("Password:", visible(entry.password) if args.reveal else "[hidden]")
            print("Notes:", visible(entry.notes))
        elif action == "edit":
            print("Blank keeps a field. A single dash clears the username or notes.")
            website = edit_field("Website", entry.website)
            username = edit_field("Username", entry.username, clearable=True)
            password = secret("New password (blank keeps current): ") or entry.password
            notes = edit_field("Notes", entry.notes, clearable=True)
            vault.change(
                entry,
                replace(
                    entry,
                    website=website,
                    username=username,
                    password=password,
                    notes=notes,
                ),
            )
            print("Entry updated.")
        elif action == "delete":
            if (
                input(
                    f"Delete {visible(entry.website)} / {visible(entry.username)}? [y/N] "
                )
                .strip()
                .lower()
                == "y"
            ):
                vault.change(entry, None)
                print("Entry deleted.")
            else:
                print("Deletion cancelled.")


def public_command(args: argparse.Namespace) -> bool:
    if args.command == "generate":
        print(
            generate(
                args.length,
                lower=args.lower,
                upper=args.upper,
                digits=args.digits,
                symbols=args.symbols,
            )
        )
    elif args.command == "strength":
        print(strength(secret("Password to evaluate: ")))
    else:
        return False
    return True


def shell(path: Path) -> None:
    commands = argparse.ArgumentParser(prog="vault", add_help=False)
    sub = commands.add_subparsers(dest="command", required=True)
    entry_commands(sub)
    for action in ("help", "lock", "unlock", "exit"):
        sub.add_parser(action)
    if path.exists():
        vault = Vault.open(path, secret("Master password: "))
    elif input("Create this vault? [y/N] ").strip().lower() == "y":
        vault = Vault.create(path, new_master())
    else:
        return
    print("Vault open. Type help for commands.")
    try:
        while True:
            try:
                line = input("vault> ").strip()
                if not line:
                    continue
                args = commands.parse_args(shlex.split(line))
                if args.command == "exit":
                    break
                if args.command == "help":
                    commands.print_help()
                elif args.command == "lock":
                    vault.lock()
                    print("Vault locked.")
                elif args.command == "unlock":
                    vault.lock()
                    vault = Vault.open(path, secret("Master password: "))
                    print("Vault open.")
                elif public_command(args):
                    continue
                else:
                    run_entry(args, vault)
            except (VaultError, OSError, ValueError) as exc:
                print(str(exc), file=sys.stderr)
            except (
                SystemExit
            ):  # argparse help or invalid input should not close an open shell.
                continue
            except (EOFError, KeyboardInterrupt):
                print()
                break
    finally:
        vault.lock()


def main(argv: list[str] | None = None) -> int:
    try:
        load_config()
        configure_logging()
        args = parser().parse_args(argv)
        if public_command(args):
            return 0
        path = vault_path(args.vault)
        if args.command == "vaults":
            print("\n".join(vault_names()) or "No local vaults.")
        elif args.command in (None, "shell"):
            shell(path)
        elif args.command == "gui":
            try:
                from .gui import launch
            except ModuleNotFoundError as exc:
                if exc.name not in {"tkinter", "_tkinter"}:
                    raise
                raise VaultError(
                    "Install Tk for your Python interpreter to use the desktop app (Fedora: python3-tkinter)."
                ) from None

            launch(args.vault)
        elif args.command == "browser-install":
            from .native import install

            print("Registered native host:", install(args.extension_id, args.browser))
        elif args.command == "init":
            Vault.create(path, new_master()).lock()
            print("Vault created.")
        elif args.command == "restore":
            Vault.restore(path, args.file, secret("Backup master password: ")).lock()
            print("Backup restored.")
        elif args.command == "sync":
            server = WebDAV(
                args.url, args.user, secret("WebDAV password: ") if args.user else ""
            )
            master = secret("Vault master password: ")
            if path.exists():
                vault = Vault.open(path, master)
                try:
                    print(synchronize(vault, server, args.conflict))
                finally:
                    vault.lock()
            else:
                download_new(path, master, server)
                print("Downloaded and opened the encrypted vault.")
        else:
            vault = Vault.open(path, secret("Master password: "))
            try:
                run_entry(args, vault)
            finally:
                vault.lock()
        return 0
    except (VaultError, OSError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130
