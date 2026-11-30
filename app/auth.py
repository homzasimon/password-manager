"""An idle session releases its key even while the interface is waiting for input."""

import threading
import time

from .utils import Locked


class Session:
    def __init__(self, key: bytes, timeout: int):
        self._key: bytes | None = key
        self._timeout = timeout
        self._deadline = time.monotonic() + timeout
        self._guard = threading.Lock()
        self._timer = self._schedule(timeout)

    def _schedule(self, delay: float) -> threading.Timer:
        timer = threading.Timer(delay, self._expire)
        timer.daemon = True
        timer.start()
        return timer

    def _expire(self) -> None:
        with self._guard:
            remaining = self._deadline - time.monotonic()
            if self._key is not None and remaining > 0:
                self._timer = self._schedule(remaining)
            else:
                self._key = None

    def key(self) -> bytes:
        with self._guard:
            now = time.monotonic()
            if self._key is None or now >= self._deadline:
                self._key = None
                raise Locked("Vault locked. Unlock it again.")
            self._deadline = now + self._timeout
            return self._key

    @property
    def locked(self) -> bool:
        with self._guard:
            return self._key is None or time.monotonic() >= self._deadline

    def lock(self) -> None:
        with self._guard:
            self._key = None
            self._timer.cancel()
