"""Parsing of process output into log records, and the handlers loggers get."""

import io
import sys
import time
import logging

import pytest

from better_launch.utils.better_logging import (
    LogSink,
    SeverityFilter,
    configure_logger,
    get_interrupting_exception,
    get_log_file_handler,
    get_screen_handler,
    make_output_record,
    parse_output,
)


def test_parse_output_recognizes_known_formats():
    messages = parse_output(
        [
            "%%WARN%%1700000000.5%%ns.talker%%from our format",
            "[ERROR] [1700000001.25] [some.node]: from the default format",
            "\x1b[33m[INFO] [1700000002.0] [colored]: with color codes\x1b[0m",
        ]
    )
    assert messages == [
        (logging.WARNING, 1700000000.5, "/ns/talker", "from our format"),
        (logging.ERROR, 1700000001.25, "/some/node", "from the default format"),
        (logging.INFO, 1700000002.0, "/colored", "with color codes"),
    ]


def test_parse_output_keeps_ros_internal_loggers_with_the_process():
    messages = parse_output(["%%WARN%%1.0%%rcl%%internal", "%%INFO%%2.0%%%%no name"])
    assert messages == [
        (logging.WARNING, 1.0, None, "[rcl] internal"),
        (logging.INFO, 2.0, None, "no name"),
    ]


def test_parse_output_continues_messages_and_keeps_unknown_text():
    messages = parse_output(
        ["plain text", "more plain text", "%%INFO%%1.0%%node%%log", "continued"]
    )
    assert messages == [
        (None, None, None, "plain text\nmore plain text"),
        (logging.INFO, 1.0, "/node", "log\ncontinued"),
    ]


def test_unknown_severity_is_never_filtered():
    unknown = make_output_record("node", None, None, "text", "stderr")
    known = make_output_record("node", logging.INFO, 5.0, "text", "stderr")

    assert unknown.levelname == "STDERR"
    assert known.levelname == "INFO" and known.created == 5.0

    level_filter = SeverityFilter(logging.ERROR)
    assert level_filter.filter(unknown)
    assert not level_filter.filter(known)


@pytest.mark.parametrize(
    "output, expected",
    [
        (None, [LogSink.SCREEN, LogSink.LOG]),
        ("screen", [LogSink.SCREEN]),
        (["log"], [LogSink.LOG]),
        ("none", []),
    ],
)
def test_configure_logger_sets_exactly_the_requested_handlers(output, expected):
    handlers = {
        LogSink.SCREEN: get_screen_handler(),
        LogSink.LOG: get_log_file_handler(),
    }
    logger = logging.getLogger(f"test_configure_logger_{output}")
    logger.addHandler(logging.NullHandler())

    configure_logger(logger, output)

    assert logger.handlers == [handlers[sink] for sink in expected]
    assert logger.propagate is False


def test_screen_handler_follows_stdout_replacements(monkeypatch):
    """The TUI replaces sys.stdout after logging has been set up."""
    replacement = io.StringIO()
    monkeypatch.setattr(sys, "stdout", replacement)

    handler = get_screen_handler()
    handler.emit(make_output_record("node", None, None, "to the new stdout", "stdout"))

    assert "to the new stdout" in replacement.getvalue()


@pytest.mark.parametrize(
    "last_line, expected",
    [
        ("KeyboardInterrupt", "KeyboardInterrupt"),
        ("rclpy.executors.ExternalShutdownException", "ExternalShutdownException"),
        (
            "rclpy._rclpy_pybind11.RCLError: failed to initialize wait set: the given "
            "context is not valid, either rcl_init() was not called or rcl_shutdown() was "
            "called., at ./src/rcl/wait.c:130",
            "RCLError",
        ),
        ("rclpy._rclpy_pybind11.RCLError: something else went wrong", None),
        ("ValueError: a real error", None),
    ],
)
def test_interruption_tracebacks_are_recognized(last_line, expected):
    traceback = "\n".join(
        [
            "Traceback (most recent call last):",
            '  File "node.py", line 1, in <module>',
            "    rclpy.spin(node)",
            last_line,
        ]
    )
    assert get_interrupting_exception(traceback) == expected
    assert get_interrupting_exception(last_line) is None


def test_parse_output_handles_large_bursts_in_linear_time():
    """Plain output arriving together is merged into one message."""
    lines = [f"plain message number {i}" for i in range(64000)]
    start = time.perf_counter()
    messages = parse_output(lines)
    elapsed = time.perf_counter() - start

    assert len(messages) == 1
    # Takes a few ms when linear, several seconds when quadratic
    assert elapsed < 1.0
