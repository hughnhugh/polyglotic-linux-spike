"""The file-lock operation shared by the Linux and macOS copy locks."""

import logging
import os
import sys
from pathlib import Path


class PosixFileLock:
    """An exclusive, non-blocking ``flock`` held for this object's lifetime."""

    folder_mode: int | None
    platform_error: str
    log: logging.Logger

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None

    def take(self) -> bool:
        if self._fd is not None:
            return True
        if sys.platform == "win32":
            raise OSError(self.platform_error)
        import fcntl

        try:
            if self.folder_mode is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            else:
                self.path.parent.mkdir(
                    mode=self.folder_mode, parents=True, exist_ok=True
                )
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as e:
            self.log.warning(
                "one copy: no lock file (%s), running regardless", e.strerror
            )
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return False
        except OSError as e:
            os.close(fd)
            self.log.warning("one copy: no lock (%s), running regardless", e.strerror)
            return True
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
