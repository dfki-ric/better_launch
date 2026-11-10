"""better_launch executes actions immediately and in order, shuts nodes down in reverse order,
and never leaves processes behind."""

import time
import signal

import pytest

from harness import PYTHON, launchfile, wait_until


def names(events: list[dict]) -> list[str]:
    return [e["fullname"].lstrip("/") for e in events]


def test_node_is_running_and_discoverable_when_node_returns(launch):
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    returned = lp.events(event="node_returned")
    assert [e["name"] for e in returned] == ["first", "second", "third"]
    assert all(e["running"] and e["connected"] for e in returned), returned

    # Each node was up before the next one was started
    ups = lp.events(event="up")
    assert names(ups) == ["first", "second", "third"]

    lp.signal(signal.SIGINT)
    lp.wait()


def test_sigint_stops_nodes_in_reverse_order_without_orphans(launch):
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    lp.signal(signal.SIGINT)
    assert lp.wait() == 0

    stopped = lp.events(event="stopped")
    assert names(stopped) == ["third", "second", "first"]
    assert {e["signal"] for e in stopped} == {"SIGINT"}
    lp.wait_for_no_processes()


def test_sigterm_leaves_no_orphans(launch):
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    lp.signal(signal.SIGTERM)
    lp.wait()
    lp.wait_for_no_processes()


@pytest.mark.xfail(
    strict=True,
    reason="SIGTERM shuts down with timeout 0, which force kills every node immediately",
)
def test_sigterm_lets_nodes_stop_gracefully(launch):
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    lp.signal(signal.SIGTERM)
    lp.wait()

    assert names(lp.events(event="stopped")) == ["third", "second", "first"]


def test_unresponsive_node_is_force_killed_after_delay(launch):
    lp = launch(
        PYTHON,
        launchfile("three_probes.launch.py"),
        "--stubborn",
        "true",
        "--bl-force-kill-delay",
        "1",
    )
    lp.wait_for_event(event="node_returned", name="third")

    start = time.monotonic()
    lp.signal(signal.SIGINT)
    lp.wait()
    elapsed = time.monotonic() - start

    # The stubborn node never reports, but the nodes before and after it stop normally
    assert names(lp.events(event="stopped")) == ["third", "first"]
    # One force kill delay plus some slack, but well below the default delay of 3s
    assert 1.0 <= elapsed < 2.8, elapsed
    lp.wait_for_no_processes()


def test_killing_the_launcher_takes_its_nodes_down(launch):
    """Even a SIGKILLed launcher must not leave its nodes running (Linux: PR_SET_PDEATHSIG)."""
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    lp.signal(signal.SIGKILL)
    lp.wait()

    lp.wait_for_no_processes()


def test_launcher_exits_when_last_node_exits(launch):
    lp = launch(PYTHON, launchfile("exit_after.launch.py"))

    assert lp.wait() == 0
    assert names(lp.events(event="exited")) == ["short_lived"]
    lp.wait_for_no_processes()


def test_keep_alive_outlives_its_nodes(launch):
    lp = launch(PYTHON, launchfile("keep_alive.launch.py"))
    lp.wait_for_event(event="exited")

    time.sleep(1.0)
    assert lp.proc.poll() is None, "launcher exited although keep_alive=True"

    # The exit was noticed and handled
    assert len(lp.events(event="on_exit")) == 1
    assert "Process has finished cleanly" in lp.output

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


def test_exception_in_launch_function_stops_started_nodes(launch):
    lp = launch(PYTHON, launchfile("raises.launch.py"))

    assert lp.wait() != 0
    assert "launchfile failure" in lp.output
    assert names(lp.events(event="stopped")) == ["bystander"]
    lp.wait_for_no_processes()


# Root cause of the respawn failures below
PDEATHSIG_BUG = (
    "respawns are started from the watcher thread and PR_SET_PDEATHSIG kills them as soon as "
    "that thread exits"
)


@pytest.mark.xfail(strict=True, reason=PDEATHSIG_BUG)
def test_node_is_respawned(launch):
    lp = launch(PYTHON, launchfile("respawn.launch.py"))

    # Each run must live its full lifetime and exit by itself
    wait_until(
        lambda: len(lp.events(event="exited", fullname="/phoenix")) == 3,
        10,
        lambda: lp.describe(),
    )
    time.sleep(1.0)
    assert len(lp.events(event="up", fullname="/phoenix")) == 3
    assert not lp.events(event="stopped", fullname="/phoenix")

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


@pytest.mark.xfail(
    strict=True,
    reason=PDEATHSIG_BUG + "; also, on_exit is called on every termination rather than "
    "once after respawns as documented",
)
def test_on_exit_is_called_once_after_respawns(launch):
    lp = launch(PYTHON, launchfile("respawn.launch.py"))
    wait_until(
        lambda: len(lp.events(event="exited", fullname="/phoenix")) == 3,
        10,
        lambda: lp.describe(),
    )
    time.sleep(1.0)
    lp.signal(signal.SIGINT)
    lp.wait()

    on_exit = lp.events(event="on_exit")
    assert len(on_exit) == 1
    assert on_exit[0]["time"] > lp.events(event="exited")[-1]["time"]


@pytest.mark.xfail(
    strict=True,
    reason=PDEATHSIG_BUG + "; also, spin() shuts down as soon as no node is running, "
    "which races the respawn",
)
def test_only_node_is_respawned(launch):
    lp = launch(PYTHON, launchfile("respawn.launch.py"), "--keeper", "false")
    lp.wait(timeout=10)

    assert len(lp.events(event="exited", fullname="/phoenix")) == 3
