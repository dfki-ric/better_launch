"""better_launch executes actions immediately and in order, shuts nodes down in reverse order,
and never leaves processes behind."""

import time
import signal
from pathlib import Path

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


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_signals_stop_nodes_in_reverse_order_without_orphans(launch, signum):
    lp = launch(PYTHON, launchfile("three_probes.launch.py"))
    lp.wait_for_event(event="node_returned", name="third")

    lp.signal(signum)
    assert lp.wait() == 0

    stopped = lp.events(event="stopped")
    assert names(stopped) == ["third", "second", "first"]
    # Like ROS2 launch, nodes are always stopped with SIGINT
    assert {e["signal"] for e in stopped} == {"SIGINT"}
    lp.wait_for_no_processes()


def run_quit(launch, *args):
    lp = launch(PYTHON, launchfile("quit.launch.py"), *args)
    lp.wait_for_event(event="quitting")
    assert lp.wait() == 0
    lp.wait_for_no_processes()
    return lp


def test_shutdown_stops_nodes_with_sigint_and_quietly(launch):
    """This is how the TUI quits."""
    lp = run_quit(launch)

    assert lp.events(event="stopped", fullname="/probe")[0]["signal"] == "SIGINT"
    # The talker's traceback is condensed
    assert "Stopped by KeyboardInterrupt" in lp.output
    assert "Traceback" not in lp.output
    assert "has died" not in lp.output


def test_quiet_shutdown_can_be_disabled(launch):
    lp = run_quit(launch, "--bl-quiet-shutdown", "false")
    assert "Traceback" in lp.output
    assert "has died" in lp.output


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_unresponsive_node_is_force_killed_after_delay(launch, signum):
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
    lp.signal(signum)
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


def test_nodes_outlive_the_thread_that_started_them(launch):
    lp = launch(PYTHON, launchfile("late_start.launch.py"))
    lp.wait_for_event(event="started")
    lp.wait_for_event(event="up", fullname="/late")

    time.sleep(1.0)
    assert not lp.events(event="stopped"), "node died with its starting thread"

    lp.signal(signal.SIGINT)
    lp.wait()
    assert lp.events(event="stopped", fullname="/late")[0]["signal"] == "SIGINT"
    lp.wait_for_no_processes()


def test_processes_do_not_wait_for_ros(launch):
    """Non-ROS processes are never discovered by ROS, so waiting for them would block."""
    lp = launch(PYTHON, launchfile("processes.launch.py"))
    started = lp.wait_for_event(event="started")

    assert started["elapsed"] < 1.0
    # No interaction with ROS was needed
    assert started["ros_node_created"] is False

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


def test_idle_processes_cost_no_cpu(launch):
    """Waiting for output of silent processes must not wake the launcher regularly."""

    def wakeups(pid: int) -> int:
        total = 0
        for status in Path(f"/proc/{pid}/task").glob("*/status"):
            for line in status.read_text().splitlines():
                if line.startswith("voluntary_ctxt_switches"):
                    total += int(line.split()[1])
        return total

    lp = launch(PYTHON, launchfile("processes.launch.py"), "--count", "20")
    lp.wait_for_event(event="started")
    time.sleep(1.0)

    before = wakeups(lp.pid)
    time.sleep(3.0)
    rate = (wakeups(lp.pid) - before) / 3.0

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()

    # Polling every process' output would cause hundreds of wakeups per second
    assert rate < 50, rate


def test_exception_in_launch_function_stops_started_nodes(launch):
    lp = launch(PYTHON, launchfile("raises.launch.py"))

    assert lp.wait() != 0
    assert "launchfile failure" in lp.output
    assert names(lp.events(event="stopped")) == ["bystander"]
    lp.wait_for_no_processes()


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

    # on_exit is called once all respawns are used up
    on_exit = lp.events(event="on_exit")
    assert len(on_exit) == 1
    assert on_exit[0]["time"] > lp.events(event="exited")[-1]["time"]

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


def test_only_node_is_respawned(launch):
    """The launcher must not exit while its last node is about to be respawned."""
    lp = launch(PYTHON, launchfile("respawn.launch.py"), "--keeper", "false")
    assert lp.wait(timeout=15) == 0

    assert len(lp.events(event="exited", fullname="/phoenix")) == 3
    assert len(lp.events(event="on_exit")) == 1
    lp.wait_for_no_processes()


def test_deliberately_stopped_node_is_not_respawned(launch):
    lp = launch(
        PYTHON,
        launchfile("respawn.launch.py"),
        "--exit_after",
        "60",
        "--stop_after",
        "1",
    )
    stopped = lp.wait_for_event(event="stopped", fullname="/phoenix")
    # Node.shutdown() lets the node stop gracefully by default
    assert stopped["signal"] == "SIGINT"

    time.sleep(1.5)
    assert len(lp.events(event="up", fullname="/phoenix")) == 1
    assert len(lp.events(event="on_exit")) == 1

    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


def test_shutdown_does_not_respawn(launch):
    lp = launch(PYTHON, launchfile("respawn.launch.py"), "--exit_after", "60")
    lp.wait_for_event(event="up", fullname="/phoenix")

    lp.signal(signal.SIGINT)
    lp.wait()

    assert len(lp.events(event="up", fullname="/phoenix")) == 1
    assert "Restarting" not in lp.output
    lp.wait_for_no_processes()
