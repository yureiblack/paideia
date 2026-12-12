"""Keeping the computer awake while the worker has a job.

Purpose
-------
A Mac left alone sleeps after a few minutes, and a sleeping Mac runs nothing:
a 262-page book's summary, about an hour of the model's work, took six hours
of a night, advancing only in the seconds the Mac woke to check its network,
and then failed. While any job runs, the worker asks macOS to stay awake with
caffeinate, the system's own tool, the way a download or a backup does; when
the last job ends, it lets the Mac sleep again.

caffeinate -i keeps the Mac from sleeping because it is idle, and -w ends it
with the worker, so a worker that is killed never leaves the Mac awake. It
cannot keep a laptop awake whose lid is closed on battery: macOS does not
allow that.

Where caffeinate is not found, as on Linux, nothing is done: a server does
not sleep when idle. KEEP_AWAKE=false turns it off.
"""

import logging
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Protocol

logger = logging.getLogger(__name__)


class Process(Protocol):
    def terminate(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def caffeinate() -> Process | None:
    """Ask macOS to stay awake until the process returned ends, or this one
    does; None where macOS's caffeinate is not found."""
    command = shutil.which("caffeinate")
    if command is None:
        return None
    return subprocess.Popen(
        [command, "-i", "-w", str(os.getpid())],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class Awake:
    """Held around each job: the computer stays awake from the first job
    that starts until the last one running ends, whichever lane runs it."""

    def __init__(self, start: Callable[[], Process | None] | None = caffeinate):
        self._start = start  # None: never asked, as KEEP_AWAKE=false says
        self._lock = threading.Lock()
        self._holders = 0
        self._process: Process | None = None

    @contextmanager
    def held(self) -> Iterator[None]:
        with self._lock:
            self._holders += 1
            if self._holders == 1 and self._start is not None:
                try:
                    self._process = self._start()
                except OSError:
                    logger.warning("Could not keep the computer awake for a job")
        try:
            yield
        finally:
            with self._lock:
                self._holders -= 1
                if self._holders == 0 and self._process is not None:
                    self._process.terminate()
                    self._process.wait(timeout=5)
                    self._process = None
