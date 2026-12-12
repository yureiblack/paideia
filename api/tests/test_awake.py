"""Tests for app/awake.py: the computer kept awake while the worker has a job.

Purpose: one hold however many jobs overlap, released when the last ends;
nothing asked when it is turned off or cannot start; the worker holding it
for exactly the length of a job; and on a Mac, caffeinate itself.
"""

import shutil
import subprocess

import pytest

from app import awake
from app.awake import Awake
from app.services import jobs
from app.worker import Worker
from tests.fakes import MockProvider


class Held:
    """A stand-in for caffeinate's process."""

    def __init__(self, started: list):
        self.ended = False
        started.append(self)

    def terminate(self):
        self.ended = True

    def wait(self, timeout=None):
        return 0


def test_overlapping_jobs_share_one_hold_until_the_last_ends():
    started: list[Held] = []
    keeper = Awake(start=lambda: Held(started))

    with keeper.held():
        with keeper.held():  # the other lane's job
            assert len(started) == 1
        assert not started[0].ended
    assert started[0].ended

    with keeper.held():  # a later job asks again
        assert len(started) == 2
    assert started[1].ended


def test_turned_off_it_asks_nothing():
    keeper = Awake(start=None)

    with keeper.held():
        pass  # nothing to start, nothing to end


def test_a_job_runs_though_the_computer_cannot_be_kept_awake(caplog):
    def cannot():
        raise OSError("not permitted")

    ran = []
    with Awake(start=cannot).held():
        ran.append(True)

    assert ran == [True]
    assert "Could not keep the computer awake" in caplog.text


def test_without_caffeinate_nothing_is_started(monkeypatch):
    monkeypatch.setattr(awake.shutil, "which", lambda name: None)

    assert awake.caffeinate() is None


def test_the_worker_holds_it_for_exactly_the_length_of_a_job(
    session_factory, monkeypatch
):
    started: list[Held] = []
    worker = Worker(
        jobs.Tools(session_factory, MockProvider()),
        "redis://localhost:6379/15",
        name="w-awake",
        awake=Awake(start=lambda: Held(started)),
    )
    seen = []
    monkeypatch.setattr(
        jobs, "claim", lambda session, lane, name: type("J", (), {"id": 1})()
    )
    monkeypatch.setattr(
        jobs, "run", lambda tools, job_id: seen.append(not started[0].ended)
    )

    assert worker.run_one("model")

    assert seen == [True]  # awake while it ran
    assert started[0].ended  # and let sleep once it ended


@pytest.mark.skipif(shutil.which("caffeinate") is None, reason="macOS only")
def test_caffeinate_asks_macos_to_stay_awake_until_it_ends():
    process = awake.caffeinate()
    assert process is not None
    try:
        held = subprocess.run(
            ["pmset", "-g", "assertions"], check=True, capture_output=True, text=True
        ).stdout
        assert "caffeinate" in held and "PreventUserIdleSystemSleep" in held
    finally:
        process.terminate()
        process.wait(timeout=5)
