from typing import Any, Callable, Iterable
import os
import re
import copy
import logging
from datetime import datetime
import enum

import better_launch.ros.logging as roslog
from .colors import get_contrast_color
from .settings import Colormode, get_settings, severity_to_loglevel


# Log format string for ROS so that we can identify and reformat its log messages.
ROSLOG_PATTERN_ROS = "%%{severity}%%{time}%%{message}"

# Regular expression matching ROSLOG_PATTERN_ROS
ROSLOG_PATTERN_BL = r"%%(?P<levelname>\w+)%%(?P<created>[\d.]+)%%(?P<msg>[\s\S]*)"

# Regular expression matching rcutils' default output format, used by nodes that changed theirs
ROSLOG_PATTERN_DEFAULT = (
    r"\[(?P<levelname>[A-Z]+)\] \[(?P<created>[\d.]+)\] \[[^\]]*\]: (?P<msg>[\s\S]*)"
)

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


def parse_output(lines: Iterable[str]) -> list[tuple[int, float, str]]:
    """Split the output lines of a process into log messages.

    Lines in a known ROS2 log format start a new message with its severity and time. Any other
    line continues the previous message, or starts a message of unknown severity (None) if there
    is none.

    Parameters
    ----------
    lines : Iterable[str]
        Lines of output that arrived together.

    Returns
    -------
    list[tuple[int, float, str]]
        The log level, timestamp and text of each message. Level and timestamp are None if
        unknown.
    """
    messages = []
    for line in lines:
        plain = strip_ansi(line)
        match = next((m for fmt in _known_formats if (m := fmt.match(plain))), None)
        if match:
            level = severity_to_loglevel(match["levelname"])
            messages.append([level, float(match["created"]), match["msg"]])
        elif messages:
            messages[-1][2] += "\n" + line
        else:
            messages.append([None, None, line])

    return [tuple(m) for m in messages]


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


# Taken from ROS2's logging.handlers. Since that module replaces itself this function is not
# accessible from the outside.
def _with_per_logger_formatting(cls):
    """Add per logger formatting capabilities to the given logging.Handler."""

    class _trait(cls):
        """A logging.Handler subclass to enable per logger formatting."""

        def __init__(self, *args, **kwargs):
            super(_trait, self).__init__(*args, **kwargs)
            self._formatters = {}

        def setFormatterFor(self, logger, formatter):
            """Set formatter for a given logger instance or logger name."""
            logger_name = logger if isinstance(logger, str) else logger.name
            self._formatters[logger_name] = formatter

        def unsetFormatterFor(self, logger):
            """Unset formatter for a given logger instance or logger name, if any."""
            logger_name = logger if isinstance(logger, str) else logger.name
            if logger_name in self._formatters:
                del self._formatters[logger_name]

        def format(self, record):  # noqa
            if record.name in self._formatters:
                formatter = self._formatters[record.name]
                return formatter.format(record)
            return super(_trait, self).format(record)

    _trait.__name__ = cls.__name__
    _trait.__doc__ = cls.__doc__
    return _trait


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
    def __init__(self, level: int = logging.NOTSET):
        """A log handler that forwards any records it receives to callbacks. Records of process
        output from ROS2 launch are parsed like the output of our own nodes first.

        Parameters
        ----------
        level : int, optional
            The minimum logging level this handler accepts.
        """
        super().__init__(level)
        self.listeners = []

    def add_listener(self, callback: Callable[[logging.LogRecord], None]):
        self.listeners.append(callback)

    def emit(self, record):
        # ROS2 launch logs each line of process output to "<process>-stdout" or "-stderr"
        # loggers, formatted as "[<process>] <line>"
        stream = record.name.rsplit("-", 1)[-1]
        if stream in ("stdout", "stderr"):
            name, _, line = record.getMessage().partition("] ")
            level, created, msg = parse_output([line])[0]
            record = make_output_record(name.lstrip("["), level, created, msg, stream)

        for cb in self.listeners:
            cb(record)


RecordForwarder = _with_per_logger_formatting(RecordForwarder)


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
        return not getattr(record, "known_severity", True) or record.levelno >= self.level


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


def configure_logger(
    logger: logging.Logger,
    output: LogSink | Iterable[LogSink] | Iterable[str] | str = None,
    screen_formatter: logging.Formatter = None,
    file_formatter: logging.Formatter = None,
) -> None:
    """Initialize the logging framework.
    """
    # TODO proper docstring
    if not output:
        output = DEFAULT_OUTPUT
    if isinstance(output, (str, LogSink)):
        output = [output]

    output = {LogSink[s.upper()] if isinstance(s, str) else s for s in output}

    for sink in output:
        if sink == LogSink.SCREEN:
            screen_handler = roslog.launch_config.get_screen_handler()
            if screen_handler not in logger.handlers:
                if not screen_formatter:
                    screen_formatter = roslog.launch_config.screen_formatter

                screen_handler.setFormatterFor(logger, screen_formatter)
                logger.addHandler(screen_handler)

        elif sink == LogSink.LOG:
            common_log_handler = roslog.launch_config.get_log_file_handler()
            if common_log_handler not in logger.handlers:
                if not file_formatter:
                    file_formatter = roslog.launch_config.file_formatter

                common_log_handler.setFormatterFor(logger, file_formatter)
                logger.addHandler(common_log_handler)

        elif sink == LogSink.OWN_LOG:
            # Make sure the logfile is not in /
            logfile = logger.name.strip("/").replace("/", os.path.sep) + ".log"

            # We use namespaces for nesting the logfile in a directory structure
            os.makedirs(
                os.path.join(roslog.launch_config.log_dir, os.path.dirname(logfile)),
                exist_ok=True,
            )

            own_log_handler = roslog.launch_config.get_log_file_handler(logfile)
            set_level(own_log_handler, get_settings().file_log_level)
            if own_log_handler not in logger.handlers:
                if not file_formatter:
                    file_formatter = roslog.launch_config.file_formatter

                own_log_handler.setFormatterFor(logger, file_formatter)
                logger.addHandler(own_log_handler)

    # roslog.get_logger always attaches the screen and common log file handlers, so we have to
    # remove those that were not requested
    if LogSink.SCREEN not in output:
        logger.removeHandler(roslog.launch_config.get_screen_handler())
    if LogSink.LOG not in output:
        logger.removeHandler(roslog.launch_config.get_log_file_handler())


def init_logging(
    log_config: roslog.LaunchConfig,
) -> None:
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

    # We'll handle formatting and color ourselves, just get the nodes to comply
    os.environ["RCUTILS_CONSOLE_OUTPUT_FORMAT"] = ROSLOG_PATTERN_ROS
    os.environ["RCUTILS_COLORIZED_OUTPUT"] = "0"

    log_config.level = logging.INFO

    log_config.screen_formatter = PrettyLogFormatter(
        format=config.screen_log_format,
        source_colors=src_color,
        log_colors=log_color,
        max_message_length=config.print_limit,
    )
    log_config.file_formatter = PrettyLogFormatter(
        format=config.file_log_format, strip_message_colors=True
    )

    # Applies to all loggers using these handlers
    set_level(log_config.get_screen_handler(), config.screen_log_level)
    set_level(log_config.get_log_file_handler(), config.file_log_level)
