from dataclasses import dataclass
from uuid import UUID, uuid4

from .utils import VaultError


@dataclass(frozen=True, repr=False)
class Entry:
    id: str
    website: str
    username: str
    password: str
    notes: str = ""

    def __post_init__(self) -> None:
        try:
            valid_id = isinstance(self.id, str) and UUID(self.id).hex == self.id
        except ValueError:
            valid_id = False
        if not valid_id:
            raise VaultError("Invalid entry ID.")
        for field, limit in (
            ("website", 2048),
            ("username", 1024),
            ("password", 4096),
            ("notes", 65536),
        ):
            value = getattr(self, field)
            if not isinstance(value, str) or len(value) > limit:
                raise VaultError(f"Invalid {field}. The limit is {limit} characters.")
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise VaultError(f"Invalid text in {field}.") from None
        if not self.website.strip() or not self.password:
            raise VaultError("Website and password are required.")

    @classmethod
    def new(
        cls, website: str, username: str, password: str, notes: str = ""
    ) -> "Entry":
        return cls(uuid4().hex, website.strip(), username, password, notes)
