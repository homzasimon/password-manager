"""Configuration and filesystem helpers shared by every interface."""

import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv


class VaultError(Exception):
    """An expected error whose message is safe to display."""


class Locked(VaultError):
    """The session must be unlocked again."""


def load_config() -> None:
    load_dotenv(
        Path.home() / ".password-manager" / "config.env",
        override=False,
        interpolate=False,
    )


def home_dir() -> Path:
    return Path(
        os.environ.get("PM_HOME") or Path.home() / ".password-manager"
    ).expanduser()


def vault_path(name: str) -> Path:
    reserved = {
        "con",
        "aux",
        "prn",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", name)
        or name in reserved
    ):
        raise VaultError(
            "Use a vault name of 1–48 lowercase letters, digits, hyphens or underscores, starting with a letter or digit."
        )
    return home_dir() / (name + ".sqlite3")


def vault_names() -> list[str]:
    return sorted(p.stem for p in home_dir().glob("*.sqlite3") if p.is_file())


def lock_timeout() -> int:
    try:
        seconds = int(os.environ.get("PM_TIMEOUT", "300"))
    except ValueError:
        seconds = 0
    if not 1 <= seconds <= 86400:
        raise VaultError("PM_TIMEOUT must be a whole number from 1 to 86400 seconds.")
    return seconds


def configure_logging() -> None:
    level = os.environ.get("PM_LOG_LEVEL", "WARNING").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise VaultError("Invalid PM_LOG_LEVEL.")
    logging.basicConfig(level=level, format="%(levelname)s %(message)s")


def read_limited(stream, limit: int) -> bytes:
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise VaultError("The vault exceeds the supported size.")
    return data


def write_new_file(path: Path, data: bytes) -> None:
    try:
        fd = os.open(
            path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
            0o600,
        )
    except FileExistsError:
        raise VaultError(
            "That backup file already exists. Choose a new filename."
        ) from None
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
