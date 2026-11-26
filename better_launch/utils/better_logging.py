"""Logging for better_launch. All output ends up on the screen and in log files, formatted
consistently:

- [init_logging][] sets up the shared screen and log file handlers according to the settings and
  attaches them to the root logger, so that loggers not managed by better_launch (e.g. of
  libraries used in a launchfile) are handled as well.
- [get_logger][] returns a logger whose output goes exactly to the requested [LogSink][]s.
- Output of node processes is turned into log records by [parse_output][] and
  [make_output_record][]. [ROS_LOG_ENV][] asks ROS2 nodes to use a format we can parse.
"""

from typing import Any, Callable, Iterable
import os
import re
import sys
import copy
import socket
import logging
import logging.handlers
import warnings
from datetime import datetime
import enum

from .colors import get_contrast_color
from .settings import (
    Colormode,
    get_settings,
    severity_to_loglevel,
    default_screen_format,
    default_file_format,
)


# Log format string for ROS so that we can identify and reformat its log messages.
ROSLOG_PATTERN_ROS = "%%{severity}%%{time}%%{name}%%{message}"

# Env vars for node processes so that their output can be parsed
ROS_LOG_ENV = {
    "RCUTILS_CONSOLE_OUTPUT_FORMAT": ROSLOG_PATTERN_ROS,
    "RCUTILS_COLORIZED_OUTPUT": "0",
}

# Regular expression matching ROSLOG_PATTERN_ROS
ROSLOG_PATTERN_BL = (
    r"%%(?P<levelname>\w+)%%(?P<created>[\d.]+)%%(?P<name>[^%\n]*)%%(?P<msg>[\s\S]*)"
)

# Regular expression matching rcutils' default output format, used by nodes that changed theirs
ROSLOG_PATTERN_DEFAULT = (
    r"\[(?P<levelname>[A-Z]+)\] \[(?P<created>[\d.]+)\] \[(?P<name>[^\]]*)\]: "
    r"(?P<msg>[\s\S]*)"
)

# Prefixes of ROS2's own loggers, which don't represent a node
_ros_internal_loggers = ("rcl", "rmw", "rcutils")

_known_formats = [re.compile(ROSLOG_PATTERN_BL), re.compile(ROSLOG_PATTERN_DEFAULT)]
_ansi_codes = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences like color codes from a string.

    Parameters
    ----------
    text : str
        The text to clean up.

    Returns
    -------
    str
        The text without any ANSI escape sequences.
    """
    return _ansi_codes.sub("", text)


def parse_output(lines: Iterable[str]) -> list[tuple[int, float, str, str]]:
    """Split the output lines of a process into log messages.

    Lines in a known ROS2 log format start a new message with its severity, time and source.
    Any other line continues the previous message, or starts a message of unknown severity if
    there is none.

    The source is the node a message was logged by, e.g. `/ns/talker` for the logger name
    `ns.talker`. This allows to tell the nodes of a process apart, e.g. components in a
    container. Messages of ROS2's own loggers like `rcl` have no source, instead their logger
    name is prepended to the message.

    Parameters
    ----------
    lines : Iterable[str]
        Lines of output that arrived together.

    Returns
    -------
    list[tuple[int, float, str, str]]
        The log level, timestamp, source and text of each message. All but the text are None if
        unknown.
    """
    messages = []
    for line in lines:
        plain = strip_ansi(line)
        match = next((m for fmt in _known_formats if (m := fmt.match(plain))), None)
        if match:
            level = severity_to_loglevel(match["levelname"])
            name, msg = match["name"], match["msg"]
            if not name or name.startswith(_ros_internal_loggers):
                source = None
                if name:
                    msg = f"[{name}] {msg}"
            else:
                source = "/" + name.replace(".", "/")
            messages.append((level, float(match["created"]), source, [msg]))
        elif messages:
            messages[-1][3].append(line)
        else:
            messages.append((None, None, None, [line]))

    # Joining once avoids quadratic costs for large bursts of output
    return [
        (level, created, source, "\n".join(text))
        for level, created, source, text in messages
    ]


# The last line of tracebacks of nodes that were interrupted by a shutdown request
_interruptions = re.compile(
    r"^(?:\S+\.)?(?P<name>KeyboardInterrupt|ExternalShutdownException"
    r"|RCLError(?=: .*context is not valid))"
)


def get_interrupting_exception(msg: str) -> str:
    """Check whether a message is the traceback of a python ROS2 node that was interrupted by a
    shutdown request, as many nodes don't handle these.

    Parameters
    ----------
    msg : str
        The message to check.

    Returns
    -------
    str
        The name of the exception that interrupted the node, or None if the message is not such
        a traceback.
    """
    lines = msg.strip().splitlines()
    if not lines or not lines[0].startswith("Traceback (most recent call last):"):
        return None

    match = _interruptions.match(lines[-1])
    return match["name"] if match else None


def make_output_record(
    name: str, level: int, created: float, msg: str, stream: str
) -> logging.LogRecord:
    """Create a log record for a message parsed from process output (see [parse_output][]).

    Messages of unknown severity are named after their stream (e.g. STDOUT) and will never be
    filtered by log level (see [SeverityFilter][]).

    Parameters
    ----------
    name : str
        The name of the record's source, typically the name of the logger handling it.
    level : int
        The message's log level, or None if its severity is unknown.
    created : float
        The time the message was created in seconds since the epoch. If None, the current time
        is used.
    msg : str
        The message text.
    stream : str
        The stream the message was read from, e.g. "stdout" or "stderr".

    Returns
    -------
    logging.LogRecord
        A record that can be passed to `logging.Logger.handle`.
    """
    record = logging.makeLogRecord(
        {"name": name, "msg": msg, "levelno": level or logging.INFO}
    )
    record.levelname = logging.getLevelName(record.levelno)

    if created is not None:
        record.created = created
        record.msecs = (created - int(created)) * 1000

    if level is None:
        record.levelname = stream.upper()
        record.known_severity = False

    return record


class LogSink(enum.IntEnum):
    SCREEN = 0
    LOG = 1
    OWN_LOG = 2
    NONE = 3


# Print to the terminal and write to the common launch log file
DEFAULT_OUTPUT = (LogSink.SCREEN, LogSink.LOG)


default_log_colormap = {
    #  0m: resets all colors and attributes.
    # 20m: resets only attributes (underline, etc.), leaving colors unchanged.
    # 39m: resets only foreground color, leaving attributes unchanged.
    # 49m: resets only background color, leaving attributes unchanged.
    "INFO": "\x1b[92;20m",
    "WARN": "\x1b[93;20m",
    "WARNING": "\x1b[93;20m",
    "ERROR": "\x1b[91;20m",
    "CRITICAL": "\x1b[20;1;95m",
    "FATAL": "\x1b[20;1;91m",
    "DEBUG": "\x1b[36;20m",
}


# A nice amber for all logging sources
default_source_color = 222


class PrettyLogFormatter(logging.Formatter):
    def __init__(
        self,
        format: str,
        timestamp_format: str = "%Y-%m-%d %H:%M:%S.%f",
        *,
        defaults: dict[str, Any] = None,
        source_colors: (
            str | int | Iterable[int] | dict[str, Any]
        ) = default_source_color,
        log_colors: str | int | Iterable[int] | dict[str, Any] = None,
        no_colors: bool = False,
        max_message_length: int = 0,
        strip_message_colors: bool = False,
    ):
        """A specialized formatter that will try to extract various details from messages logged by ROS2 nodes and reformat them.

        The following additional keys can be used for formatting messages:
        * {sourcecolor_start}: colors subsequent characters based on the message's source until a {sourcecolor_end} is encountered.
        * {levelcolor_start}: colors subsequent characters based on the message's severity until a {levelcolor_end} is encountered.

        Colors can be specified in 3 ways:
        * an ANSI/VT100 escape sequence, typically starting with `\\e` or `\\x1b`.
        * an integer, referring to a color from the *vte* 256 colors table.
        * a tuple of 3 integers representing an RGB value.

        Parameters
        ----------
        format : str, optional
            The format this instance will use when formatting messages.
        timestamp_format : _type_, optional
            The format to use for timestamps (we like human readable here).
        defaults : dict[str, Any], optional
            Defaults the formatter may use when formatting strings.
        source_colors : str | int | Iterable[int] | dict[str, Any], optional
            Colors to use when formatting `sourcecolor_start` tags based on the source of the log report. If a string, integer or iterable, use this as the color for all sources. If None, use a different color for every source. Pass a dict to specify custom colors for a set of sources.
        log_colors : str | int | Iterable[int] | dict[str, Any], optional
            Colors to use when formatting `levelcolor_start` tags based on the log report's severity. If a string, integer or iterable, use this as the color for all sources. If None, use the default log colors from `default_log_colormap`. Pass a dict to override the colors for select log levels identified by name.
        no_colors: bool, optional
            If True, all colors will be disabled.
        max_message_length : int, optional
            Limit the length of the message content formatted by this logger. No limits are imposed if <= 0.
        strip_message_colors : bool, optional
            If True, remove color codes contained in messages, e.g. from colorized node output.
        """
        super().__init__(format, timestamp_format, "{", True, defaults=defaults)

        self.converter = datetime.fromtimestamp

        self.source_colors = {}
        if isinstance(source_colors, dict):
            self.source_colors.update(source_colors)
        elif source_colors is not None:
            self.source_colors["*"] = source_colors

        self.log_colors = dict(default_log_colormap)
        if isinstance(log_colors, dict):
            self.log_colors.update(log_colors)
        elif log_colors is not None:
            self.log_colors["*"] = log_colors

        if no_colors:
            self.source_colors["*"] = ""
            self.log_colors["*"] = ""

        self.max_message_length = max_message_length
        self.strip_message_colors = strip_message_colors

    def get_source_color(self, source: str) -> str:
        """Return the color associated with the provided source."""
        if "*" in self.source_colors:
            source = "*"
        elif source != "*" and source not in self.source_colors:
            self.source_colors[source] = get_contrast_color()

        color = self.source_colors.get(source, "")
        color_start = self.format_color(color)
        color_end = "\x1b[0m" if color_start else ""

        return color_start, color_end

    def get_loglevel_color(self, level: int | str) -> tuple[str, str]:
        if "*" in self.log_colors:
            level = "*"
        elif isinstance(level, int):
            level: str = logging.getLevelName(level)

        color = self.log_colors.get(level, "")
        color_start = self.format_color(color)
        color_end = "\x1b[0m" if color_start else ""

        return color_start, color_end

    def format_color(self, color: Any) -> str:
        if isinstance(color, str):
            return color

        if isinstance(color, int):
            return f"\x1b[38;5;{color}m"

        if isinstance(color, (tuple, list)):
            return f"\x1b[38;2;{color[0]};{color[1]};{color[2]}m"

        return ""

    def formatTime(self, record: logging.LogRecord, datefmt: str = None) -> str | float:
        try:
            dt: datetime = self.converter(record.created)
            if datefmt:
                return dt.strftime(datefmt)
            return dt.strftime(self.default_time_format)
        except Exception:
            return record.created

    def format(self, record: logging.LogRecord) -> str:
        # Records are shared between handlers, so changes must not leak into other formatters
        record = copy.copy(record)

        record.sourcecolor_start, record.sourcecolor_end = self.get_source_color(
            record.name
        )
        record.levelcolor_start, record.levelcolor_end = self.get_loglevel_color(
            record.levelname
        )

        msg = record.getMessage()
        if self.strip_message_colors:
            msg = strip_ansi(msg)
        if self.max_message_length > 0 and len(msg) > self.max_message_length:
            msg = msg[: self.max_message_length] + "..."
        record.msg = msg
        # The message has already been formatted with its arguments above.
        # Clearing record.args prevents a second '%' substitution on the truncated text,
        # which could crash if any format placeholders were removed during truncation.
        record.args = None
        return super().format(record)


class RecordForwarder(logging.Handler):
    def __init__(self, sinks: Iterable[LogSink] = None, level: int = logging.NOTSET):
        """A log handler that forwards any records it receives to callbacks. Records of process
        output from ROS2 launch are parsed like the output of our own nodes first.

        Parameters
        ----------
        sinks : Iterable[LogSink], optional
            Where the receiver should write the forwarded records to. Stored on each record as
            `bl_sinks`. If None, the receiver decides.
        level : int, optional
            The minimum logging level this handler accepts.
        """
        super().__init__(level)
        self.sinks = sorted(sinks) if sinks is not None else None
        self.listeners = []

    def add_listener(self, callback: Callable[[logging.LogRecord], None]):
        self.listeners.append(callback)

    def emit(self, record):
        # ROS2 launch logs each line of process output to "<process>-stdout" or "-stderr"
        # loggers, formatted as "[<process>] <line>"
        stream = record.name.rsplit("-", 1)[-1]
        if stream in ("stdout", "stderr"):
            process, _, line = record.getMessage().partition("] ")
            level, created, source, msg = parse_output([line])[0]
            name = source or process.lstrip("[")
            record = make_output_record(name, level, created, msg, stream)

        if self.sinks is not None:
            record.bl_sinks = self.sinks

        for cb in self.listeners:
            cb(record)


class StubbornHandler(logging.Handler):
    """This handler resists the common changes ROS2 attempts to make for its logging so that our formatters can work properly.

    The ROS2 launch system assigns the same formatter to many sources using special wrappers. However, we don't want our log forwarders and formatters to be replaced just like that.

    Parameters
    ----------
    actual_handler : logging.Handler
        The handler which will actually handle any incoming log records.
    """

    def __init__(self, actual_handler: logging.Handler, level: int = logging.INFO):
        super().__init__(level)
        self.actual_handler = actual_handler

    def setFormatterFor(self, logger, formatter):
        return

    def unsetFormatterFor(self, logger):
        return

    def emit(self, record):
        self.actual_handler.emit(record)

    def format(self, record):
        return self.actual_handler.format(record)


class SeverityFilter(logging.Filter):
    def __init__(self, level: int):
        """A filter that lets records pass that have at least the given level, or whose severity
        is unknown (see [make_output_record][]).

        Parameters
        ----------
        level : int
            The minimum log level of records with a known severity.
        """
        super().__init__()
        self.level = level

    def filter(self, record: logging.LogRecord) -> bool:
        return (
            not getattr(record, "known_severity", True) or record.levelno >= self.level
        )


def set_level(handler: logging.Handler, level: int) -> None:
    """Set the minimum level of records a handler accepts. Records of unknown severity are
    always accepted (see [SeverityFilter][]).

    Parameters
    ----------
    handler : logging.Handler
        The handler to configure. Any previously set level is replaced.
    level : int
        The minimum log level, e.g. `logging.WARNING`.
    """
    for f in [f for f in handler.filters if isinstance(f, SeverityFilter)]:
        handler.removeFilter(f)
    handler.addFilter(SeverityFilter(level))


# The following functions for the log directory are taken from ROS2 launch, so that the log
# directories follow the same layout:
# https://github.com/ros2/launch/blob/rolling/launch/launch/logging/__init__.py
#
# Copyright 2019 Open Source Robotics Foundation, Inc.
# Licensed under the Apache License, Version 2.0 (http://www.apache.org/licenses/LICENSE-2.0)


def _get_logging_directory() -> str:
    """Use $ROS_LOG_DIR if set and not empty, otherwise $ROS_HOME/log, using ~/.ros for ROS_HOME
    if not set or empty."""
    log_dir = os.environ.get("ROS_LOG_DIR")
    if not log_dir:
        log_dir = os.environ.get("ROS_HOME")
        if not log_dir:
            log_dir = os.path.join("~", ".ros")
        log_dir = os.path.join(log_dir, "log")
    return os.path.normpath(os.path.expanduser(log_dir))


def _make_unique_log_dir(*, base_path: str) -> str:
    """Make a unique directory for logging below base_path and return its path."""
    while True:
        now = datetime.now()
        datetime_str = now.strftime("%Y-%m-%d-%H-%M-%S-%f")
        log_dirname = f"{datetime_str}-{socket.gethostname()}-{os.getpid()}"
        log_dir = os.path.join(base_path, log_dirname)
        if not os.path.isdir(log_dir):
            os.makedirs(log_dir, exist_ok=True)
            return log_dir


def _renew_latest_log_dir(*, log_dir: str) -> bool:
    """Point the 'latest' symlink next to log_dir to it. Return False if that's not possible."""
    base_dir = os.path.dirname(log_dir)
    latest_dir = os.path.join(base_dir, "latest")
    if os.path.lexists(latest_dir):
        if not os.path.islink(latest_dir):
            return False
        os.unlink(latest_dir)
    os.symlink(log_dir, latest_dir, target_is_directory=True)
    return True


# End of ROS2 launch code


class _StdoutHandler(logging.StreamHandler):
    """Writes to whatever sys.stdout is at the time of writing. The TUI replaces sys.stdout after
    logging has been set up, and output must still go through its replacement."""

    def __init__(self):
        super().__init__(sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, value):
        pass


# Shared by all loggers, see init_logging
_screen_handler = _StdoutHandler()
_screen_handler.setFormatter(PrettyLogFormatter(default_screen_format))
_file_formatter = PrettyLogFormatter(default_file_format, strip_message_colors=True)
_file_handlers: dict[str, logging.Handler] = {}
_log_dir: str = None


def get_log_dir() -> str:
    """Get the directory for this run's log files, creating it on first call.

    Returns
    -------
    str
        The log directory's path, following the layout of ROS2 launch.
    """
    global _log_dir
    if _log_dir is None:
        _log_dir = _make_unique_log_dir(base_path=_get_logging_directory())
        try:
            if not _renew_latest_log_dir(log_dir=_log_dir):
                warnings.warn("Cannot create a symlink to latest log directory")
        except OSError as e:
            warnings.warn(f"Cannot create a symlink to latest log directory: {e}")
    return _log_dir


def get_screen_handler() -> logging.Handler:
    """Get the handler printing to the screen.

    Returns
    -------
    logging.Handler
        The handler shared by all loggers printing to the screen.
    """
    return _screen_handler


def get_log_file_handler(file_name: str = "launch.log") -> logging.Handler:
    """Get the handler writing to the given log file, creating it if necessary.

    Parameters
    ----------
    file_name : str, optional
        The log file's path relative to [get_log_dir][]. Defaults to the common log file.

    Returns
    -------
    logging.Handler
        The handler for the log file. Always the same for the same file name.
    """
    if file_name not in _file_handlers:
        path = os.path.join(get_log_dir(), file_name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.name == "nt":
            handler = logging.FileHandler(path, encoding="utf-8")
        else:
            # Reopens the file if it was rotated, e.g. by logrotate
            handler = logging.handlers.WatchedFileHandler(path, encoding="utf-8")
        handler.setFormatter(_file_formatter)
        _file_handlers[file_name] = handler
    return _file_handlers[file_name]


def configure_logger(
    logger: logging.Logger,
    output: LogSink | Iterable[LogSink] | Iterable[str] | str = None,
) -> None:
    """Make a logger's output go exactly to the requested sinks.

    Parameters
    ----------
    logger : logging.Logger
        The logger to configure. Any handlers it had before are replaced.
    output : LogSink | Iterable[LogSink] | Iterable[str] | str, optional
        Where the logger's output should go: `screen` to print to the terminal, `log` to write
        to the common log file, `own_log` to write to a log file of its own, and `none` to not
        write any output anywhere. Defaults to [DEFAULT_OUTPUT][].
    """
    if not output:
        output = DEFAULT_OUTPUT
    if isinstance(output, (str, LogSink)):
        output = [output]
    output = {LogSink[s.upper()] if isinstance(s, str) else s for s in output}

    handlers = []
    if LogSink.SCREEN in output:
        handlers.append(get_screen_handler())
    if LogSink.LOG in output:
        handlers.append(get_log_file_handler())
    if LogSink.OWN_LOG in output:
        # We use namespaces for nesting the logfile in a directory structure
        logfile = logger.name.strip("/").replace("/", os.path.sep) + ".log"
        own_log_handler = get_log_file_handler(logfile)
        set_level(own_log_handler, get_settings().file_log_level)
        handlers.append(own_log_handler)

    logger.handlers = handlers
    # Loggers without our handlers end up at the root logger instead
    logger.propagate = False


def get_logger(
    name: str, output: LogSink | Iterable[LogSink] | Iterable[str] | str = None
) -> logging.Logger:
    """Get a logger whose output goes exactly to the requested sinks (see [configure_logger][]).

    Parameters
    ----------
    name : str
        The logger's name.
    output : LogSink | Iterable[LogSink] | Iterable[str] | str, optional
        Where the logger's output should go. Defaults to [DEFAULT_OUTPUT][].

    Returns
    -------
    logging.Logger
        The configured logger.
    """
    logger = logging.getLogger(name)
    configure_logger(logger, output)
    return logger


def init_logging() -> None:
    """Set up the shared log handlers and formatters according to the current settings. Should be
    called once before anything is logged."""
    config = get_settings()
    if config.colormode == Colormode.DEFAULT:
        src_color = default_source_color
        log_color = None
    elif config.colormode == Colormode.SEVERITY:
        src_color = ""
        log_color = None
    elif config.colormode == Colormode.SOURCE:
        src_color = None
        log_color = ""
    elif config.colormode == Colormode.NONE:
        src_color = ""
        log_color = ""
    elif config.colormode == Colormode.RAINBOW:
        src_color = None
        log_color = None
    else:
        raise ValueError(f"Invalid colormode {config.colormode}")

    global _file_formatter
    _file_formatter = PrettyLogFormatter(
        format=config.file_log_format, strip_message_colors=True
    )
    for handler in _file_handlers.values():
        handler.setFormatter(_file_formatter)

    screen_handler = get_screen_handler()
    screen_handler.setFormatter(
        PrettyLogFormatter(
            format=config.screen_log_format,
            source_colors=src_color,
            log_colors=log_color,
            max_message_length=config.print_limit,
        )
    )
    set_level(screen_handler, config.screen_log_level)

    file_handler = get_log_file_handler()
    set_level(file_handler, config.file_log_level)

    # Loggers not managed by better_launch (e.g. of libraries) end up here
    root = logging.getLogger()
    for handler in (screen_handler, file_handler):
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(min(config.screen_log_level, config.file_log_level))
