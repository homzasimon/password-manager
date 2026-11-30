import itertools
import secrets
import string

from .utils import VaultError


def generate(
    length: int = 24,
    *,
    lower: bool = True,
    upper: bool = True,
    digits: bool = True,
    symbols: bool = True,
) -> str:
    groups = [
        chars
        for enabled, chars in (
            (lower, string.ascii_lowercase),
            (upper, string.ascii_uppercase),
            (digits, string.digits),
            (symbols, string.punctuation),
        )
        if enabled
    ]
    if not groups or not len(groups) <= length <= 256:
        raise VaultError(
            "Select at least one group and a length between the number of groups and 256."
        )
    alphabet = "".join(groups)
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(char in group for char in password) for group in groups):
            return password


def strength(password: str) -> str:
    folded = password.casefold()
    common = ("password", "qwerty", "letmein", "123456", "abcdef", "iloveyou")
    repeated = bool(password) and folded in (folded + folded)[1:-1]
    if (
        len(password) < 10
        or len(set(folded)) < 5
        or repeated
        or any(word in folded for word in common)
    ):
        return "weak"
    longest_run = max(len(list(chars)) for _, chars in itertools.groupby(folded))
    if len(password) >= 16 and len(set(folded)) >= 8 and longest_run <= 3:
        return "strong"
    return "fair"
