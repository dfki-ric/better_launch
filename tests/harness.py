"""Helpers for running launchfiles in subprocesses and observing what they do."""

import os
import sys
import json
import time
import uuid
import signal
import threading
import subprocess
from pathlib import Path
from typing import Any, Callable

import psutil


TESTS_DIR = Path(__file__).parent
LAUNCHFILES = TESTS_DIR / "launchfiles"
PROBE = LAUNCHFILES / "probe_node.py"
PYTHON = sys.executable


def launchfile(name: str) -> str:
    return str(LAUNCHFILES / name)


def wait_until(
    predicate: Callable[[], Any], timeout: float, message: str | Callable[[], str]
) -> Any:
    """Poll `predicate` until it returns something truthy and return that. `message` may be a
    callable so that it describes the state at the time of failure."""
    deadline = time.monotonic() + timeout
    while True:
        res = predicate()
        if res:
            return res
        if time.monotonic() > deadline:
            if callable(message):
                message = message()
            raise AssertionError(f"Timed out after {timeout}s: {message}")
        time.sleep(0.05)


class Launch:
    """A launch process running in its own session.

    All processes started by it inherit a unique marker in their environment, which lets us find
    them even after they have been orphaned and reparented.
    """

    def __init__(self, cmd: list[str], tmp_path: Path, env: dict[str, str] = None):
        self.marker = uuid.uuid4().hex
        self.report_path = tmp_path / f"report-{self.marker}.jsonl"
        self.report_path.touch()

        full_env = dict(os.environ)
        full_env.update(
            {
                "BL_TEST_MARKER": self.marker,
                "BL_TEST_REPORT": str(self.report_path),
                "BL_TEST_LAUNCHFILES": str(LAUNCHFILES),
                "PYTHONUNBUFFERED": "1",
            }
        )
        full_env.update(env or {})

        self.cmd = cmd
        self.proc = subprocess.Popen(
            cmd,
            env=full_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            # Keep signals meant for pytest away from the launcher and vice versa
            start_new_session=True,
        )

        self._lines: list[str] = []
        threading.Thread(target=self._read_output, daemon=True).start()

    def _read_output(self) -> None:
        for line in self.proc.stdout:
            self._lines.append(line)

    @property
    def output(self) -> str:
        return "".join(self._lines)

    @property
    def pid(self) -> int:
        return self.proc.pid

    def events(self, **match) -> list[dict]:
        """All reported events whose fields equal the given values, in order of reporting."""
        events = []
        for line in self.report_path.read_text().splitlines():
            event = json.loads(line)
            if all(event.get(k) == v for k, v in match.items()):
                events.append(event)
        return events

    def wait_for_event(self, timeout: float = 15.0, **match) -> dict:
        """Wait for the first event matching the given values and return it."""
        return wait_until(
            lambda: (self.events(**match) or [None])[0],
            timeout,
            lambda: f"event {match}\n{self.describe()}",
        )

    def signal(self, signum: int = signal.SIGINT) -> None:
        self.proc.send_signal(signum)

    def wait(self, timeout: float = 30.0) -> int:
        """Wait for the launch process to exit and return its exit code."""
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            raise AssertionError(
                f"Launch did not exit within {timeout}s\n{self.describe()}"
            ) from None

    def processes(self) -> list[psutil.Process]:
        """All living processes carrying this launch's marker, including the launcher itself."""
        found = []
        for p in psutil.process_iter():
            try:
                if p.status() == psutil.STATUS_ZOMBIE:
                    continue
                if p.environ().get("BL_TEST_MARKER") == self.marker:
                    found.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
        return found

    def wait_for_no_processes(self, timeout: float = 10.0) -> None:
        """Assert that the launcher and everything it started is gone (i.e. no orphans)."""
        try:
            wait_until(lambda: not self.processes(), timeout, "")
        except AssertionError:
            survivors = [f"{p.pid}: {' '.join(p.cmdline())}" for p in self.processes()]
            raise AssertionError(
                "Processes survived the launcher:\n"
                + "\n".join(survivors)
                + f"\n{self.describe()}"
            ) from None

    def kill_all(self) -> None:
        for p in self.processes():
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            pass

    def describe(self) -> str:
        return (
            f"--- command: {' '.join(self.cmd)}\n"
            f"--- report:\n{self.report_path.read_text()}"
            f"--- output:\n{self.output}"
        )


class RosObserver:
    """Observes the ROS2 graph from the test process."""

    def __init__(self):
        import rclpy

        self._rclpy = rclpy
        self._context = rclpy.Context()
        rclpy.init(context=self._context)
        self.node = rclpy.create_node("bl_test_observer", context=self._context)

    def close(self) -> None:
        self.node.destroy_node()
        self._rclpy.shutdown(context=self._context)

    def node_names(self) -> set[str]:
        return {
            ns.rstrip("/") + "/" + name
            for name, ns in self.node.get_node_names_and_namespaces()
        }

    def wait_for_node(self, fullname: str, timeout: float = 15.0) -> None:
        wait_until(
            lambda: fullname in self.node_names(),
            timeout,
            lambda: f"node {fullname} to appear (known: {sorted(self.node_names())})",
        )

    def wait_for_node_gone(self, fullname: str, timeout: float = 15.0) -> None:
        wait_until(
            lambda: fullname not in self.node_names(),
            timeout,
            f"node {fullname} to disappear",
        )

    def lifecycle_state(self, fullname: str, timeout: float = 10.0) -> str:
        from lifecycle_msgs.srv import GetState

        client = self.node.create_client(GetState, f"{fullname}/get_state")
        try:
            if not client.wait_for_service(timeout_sec=timeout):
                raise AssertionError(f"{fullname}/get_state not available")

            future = client.call_async(GetState.Request())
            executor = self._rclpy.executors.SingleThreadedExecutor(
                context=self._context
            )
            executor.add_node(self.node)
            executor.spin_until_future_complete(future, timeout_sec=timeout)
            executor.remove_node(self.node)

            if not future.done():
                raise AssertionError(f"{fullname}/get_state did not respond")
            return future.result().current_state.label
        finally:
            self.node.destroy_client(client)
