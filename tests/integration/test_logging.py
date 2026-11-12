"""All output of all processes passes through better_launch: it reaches the screen and log files
as requested and attributed to its source, no matter how a process formats its output."""

import re
import signal
from pathlib import Path

import pytest

from harness import PYTHON, Launch, launchfile


ANSI = "\x1b["
# Screen records start with "[LEVEL] [source] [time]"
HEADER = re.compile(r"^\[\w+\] \[[^\]]+\] \[")


class LogRun:
    """The screen output and log files of a finished launch."""

    def __init__(self, lp: Launch):
        self.screen = lp.output
        self.log_dir = Path(
            re.search(r"log files were saved at (\S+)", self.screen).group(1)
        )
        self.common_log = (self.log_dir / "launch.log").read_text()

    def screen_lines_with(self, text: str) -> list[str]:
        return [line for line in self.screen.splitlines() if text in line]

    def header_of(self, text: str) -> str:
        """The header line of the screen record containing text, which names its source.
        Records are written as a whole, so the nearest header above the text belongs to it."""
        lines = self.screen.splitlines()
        idx = next(i for i, line in enumerate(lines) if text in line)
        return next(
            line
            for line in reversed(lines[: idx + 1])
            if HEADER.match(re.sub(r"\x1b\[[0-9;]*m", "", line))
        )


def run_logging(tmp_path, *args: str) -> LogRun:
    lp = Launch([PYTHON, launchfile("logging.launch.py"), *args], tmp_path)
    try:
        assert lp.wait() == 0, lp.describe()
        lp.wait_for_no_processes()
        return LogRun(lp)
    finally:
        lp.kill_all()


@pytest.fixture(scope="module")
def default_run(tmp_path_factory) -> LogRun:
    return run_logging(tmp_path_factory.mktemp("logging"))


def test_output_is_attributed_to_its_node(default_run):
    assert "/loud" in default_run.header_of("probe says TOKEN_SCREEN")
    assert "/loud" in default_run.header_of("probe logs TOKEN_ROSLOG warn")


def test_output_sinks_are_exact(default_run):
    run = default_run

    # Default: screen and the common log file
    for text in ("probe says TOKEN_SCREEN", "probe logs TOKEN_ROSLOG info"):
        assert text in run.screen
        assert text in run.common_log

    # "log": only the common log file
    assert "probe says TOKEN_LOG" not in run.screen
    assert "probe says TOKEN_LOG" in run.common_log

    # "own_log": only the node's own log file
    assert "probe says TOKEN_OWN" not in run.screen + run.common_log
    assert "probe says TOKEN_OWN" in (run.log_dir / "own.log").read_text()

    # "none": nowhere
    assert "probe says TOKEN_NONE" not in run.screen + run.common_log


@pytest.mark.parametrize("token", ["TOKEN_CUSTOM", "TOKEN_ISOLATED", "TOKEN_COLOR"])
def test_nodes_with_their_own_log_format(default_run, token):
    """Nodes may change their log format or drop the one better_launch asks for."""
    for level in ("info", "warn"):
        message = f"probe logs {token} {level}"
        assert message in default_run.screen
        assert message in default_run.common_log


@pytest.mark.xfail(
    strict=True,
    reason="color codes in node output are written to log files unchanged",
)
def test_log_files_contain_no_color_codes(default_run):
    lines = [
        line for line in default_run.common_log.splitlines() if "TOKEN_COLOR" in line
    ]
    assert lines
    assert not [line for line in lines if ANSI in line]


def test_output_of_non_ros_processes(default_run):
    run = default_run
    assert "plain process prints TOKEN_PLAIN" in run.screen
    assert "plain process prints TOKEN_PLAIN" in run.common_log

    # A traceback stays together as one message
    lines = run.screen.splitlines()
    start = next(i for i, line in enumerate(lines) if "Traceback" in line)
    end = next(
        i for i, line in enumerate(lines) if "ValueError: TOKEN_TRACEBACK" in line
    )
    assert all(
        line.startswith((" ", "Traceback", "ValueError"))
        for line in lines[start : end + 1]
    ), "\n".join(lines[start : end + 1])


@pytest.mark.xfail(
    strict=True,
    reason="importing better_launch installs a logger class with propagate=False, so loggers outside of better_launch are never handled (only python's last resort handler prints them)",
)
def test_python_logging_reaches_screen_and_log(default_run):
    assert "python logs TOKEN_PYLOG" in default_run.screen
    assert "python logs TOKEN_PYLOG" in default_run.common_log


@pytest.mark.xfail(
    strict=True,
    reason="level filters are never attached to node loggers, and would see the output stream's level instead of the ROS severity",
)
def test_screen_log_level(tmp_path):
    run = run_logging(tmp_path, "--bl-screen-log-level", "warning")
    assert "probe logs TOKEN_ROSLOG warn" in run.screen
    assert "probe logs TOKEN_ROSLOG info" not in run.screen
    assert "probe logs TOKEN_ROSLOG info" in run.common_log


@pytest.mark.xfail(
    strict=True,
    reason="level filters are never attached to node loggers, and would see the output stream's level instead of the ROS severity",
)
def test_file_log_level(tmp_path):
    run = run_logging(tmp_path, "--bl-file-log-level", "warning")
    assert "probe logs TOKEN_ROSLOG warn" in run.common_log
    assert "probe logs TOKEN_ROSLOG info" not in run.common_log
    assert "probe logs TOKEN_ROSLOG info" in run.screen


def test_output_of_unknown_severity_is_never_filtered(tmp_path):
    run = run_logging(tmp_path, "--bl-screen-log-level", "error")
    assert "probe says TOKEN_SCREEN" in run.screen
    assert "plain process prints TOKEN_PLAIN" in run.screen


@pytest.mark.xfail(
    strict=True,
    reason="PrettyLogFormatter truncates the shared LogRecord, which is then also written to the log files",
)
def test_print_limit_only_affects_the_screen(tmp_path):
    run = run_logging(tmp_path, "--bl-print-limit", "15")
    assert "probe says TOKEN_SCREEN" not in run.screen
    assert "probe says TOKEN_SCREEN" in run.common_log


def test_colormode_none(tmp_path):
    run = run_logging(tmp_path, "--bl-colormode", "none")
    assert ANSI not in run.header_of("probe says TOKEN_SCREEN")


@pytest.fixture(scope="module")
def ros2_include_run(tmp_path_factory) -> LogRun:
    lp = Launch(
        [PYTHON, launchfile("include_ros2.launch.py")], tmp_path_factory.mktemp("ros2")
    )
    try:
        lp.wait_for_event(timeout=30, event="up")
        lp.signal(signal.SIGINT)
        lp.wait()
        lp.wait_for_no_processes()
        return LogRun(lp)
    finally:
        lp.kill_all()


def test_ros_logs_of_included_ros2_nodes(ros2_include_run):
    run = ros2_include_run
    assert "probe logs TOKEN_ROS2_LOG warn" in run.screen
    assert "probe logs TOKEN_ROS2_LOG warn" in run.common_log


@pytest.mark.xfail(
    strict=True,
    reason="the injected RCUTILS format has no {name}, so output is attributed to the process (here ROS2 launch's process name) instead of the node",
)
def test_ros_logs_of_included_ros2_nodes_are_attributed_to_the_node(ros2_include_run):
    assert "ros2_probe" in ros2_include_run.header_of("probe logs TOKEN_ROS2_LOG warn")


@pytest.mark.xfail(
    strict=True,
    reason="ROS2 launch writes 'log' output to its own log files in the launch service process",
)
def test_stdout_of_included_ros2_nodes_reaches_better_launch_logs(ros2_include_run):
    """ROS2 launch sends stdout of nodes only to its log file by default. It must still end up
    in better_launch's log, not in a separate one of the ROS2 launch service."""
    assert "probe says TOKEN_ROS2_PRINT" in ros2_include_run.common_log
