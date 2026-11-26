from typing import Any
import os
import logging
from enum import IntEnum
from dataclasses import dataclass, field, fields, Field, asdict
import click


class Colormode(IntEnum):
    # Color messages based on their severity and highlight the sources in one color
    DEFAULT = 0

    # Color messages only based on their severity
    SEVERITY = 1

    # Color messages only based on the logging source
    SOURCE = 2

    # Don"t color messages
    NONE = 3

    # Give a different color to each severity and logging source
    RAINBOW = 4


_loglevels = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
    "FATAL": logging.FATAL,
}


def severity_to_loglevel(severity: str) -> int:
    if not severity:
        return logging.INFO

    return _loglevels.get(severity.upper(), logging.INFO)


class _IntOrName(click.ParamType):
    """Accepts an int or a case-insensitive name from `choices`, converted by `cast`."""

    def __init__(self, name: str, choices: dict[str, Any], cast: type = int):
        self.name = name
        self.choices = choices
        self.cast = cast

    def convert(self, value: Any, param: click.Parameter, ctx: click.Context) -> Any:
        try:
            if isinstance(value, int):
                return self.cast(value)

            value = str(value).strip()
            if value.lstrip("-").isdigit():
                return self.cast(int(value))

            return self.cast(self.choices[value.upper()])
        except (KeyError, ValueError):
            names = ", ".join(c.lower() for c in self.choices)
            self.fail(f"{value!r} is not an int or one of {names}", param, ctx)


_colormode_type = _IntOrName("colormode", Colormode.__members__, Colormode)
_loglevel_type = _IntOrName("loglevel", _loglevels)

default_screen_format = "[{levelcolor_start}{levelname}{levelcolor_end}] [{sourcecolor_start}{name}{sourcecolor_end}] [{asctime}]\n{message}"

default_file_format = "[{levelname}] [{asctime}] {message}"


def _setting(default: Any, ptype: click.ParamType, help: str, flag: str = None):
    return field(default=default, metadata={"type": ptype, "help": help, "flag": flag})


@dataclass(frozen=True)
class BetterLaunchSettings:
    ui: bool = _setting(False, click.BOOL, "Enforce or prevent starting the TUI")
    force_kill_delay: float = _setting(
        3.0,
        click.FLOAT,
        "Time each node process has to terminate before being killed",
    )
    colormode: Colormode = _setting(
        Colormode.DEFAULT,
        _colormode_type,
        f"Set the logging color mode ({', '.join(c.name.lower() for c in Colormode)})",
    )
    print_limit: int = _setting(
        0, click.INT, "Cut off messages longer than this when printing to the terminal"
    )
    screen_log_level: int = _setting(
        logging.INFO,
        _loglevel_type,
        "Only print log messages with at least this severity (name or int)",
    )
    file_log_level: int = _setting(
        logging.INFO,
        _loglevel_type,
        "Only log messages with at least this severity (name or int)",
    )
    screen_log_format: str = _setting(
        default_screen_format,
        click.STRING,
        "Format used for printing log messages to the terminal",
    )
    file_log_format: str = _setting(
        default_file_format,
        click.STRING,
        "Format used for writing log messages to the log file",
    )
    quiet_shutdown: bool = _setting(
        True,
        click.BOOL,
        "Condense tracebacks and exit codes of nodes interrupted by a shutdown",
    )
    use_sim_time: bool = _setting(
        False,
        click.BOOL,
        "Changes the default use_sim_time setting of the root group",
        flag="--use-sim-time",
    )

    def as_dict(self) -> dict[str, Any]:
        """Returns the settings as a dict."""
        # A bit more comfortable than having to import dataclasses.asdict each time
        return asdict(self)


def setting_flag(setting: Field) -> str:
    """The command line flag of a setting, e.g. `--bl-print-limit`."""
    return setting.metadata["flag"] or "--bl-" + setting.name.replace("_", "-")


def setting_envvar(setting: Field) -> str:
    """The environment variable of a setting, e.g. `BL_PRINT_LIMIT`."""
    return "BL_" + setting.name.upper()


def resolve_settings(
    launchfile: dict[str, Any] = None, cli: dict[str, Any] = None
) -> BetterLaunchSettings:
    """Resolve the settings from all sources with priority: CLI > env > launchfile > defaults.

    Parameters
    ----------
    launchfile : dict[str, Any], optional
        Values set by the launchfile. None values are treated as unset.
    cli : dict[str, Any], optional
        Values passed on the command line. None values are treated as unset.

    Returns
    -------
    BetterLaunchSettings
        The resolved settings.
    """
    launchfile = launchfile or {}
    cli = cli or {}
    values = {}

    for setting in fields(BetterLaunchSettings):
        # Empty env vars are treated as unset
        env = os.environ.get(setting_envvar(setting)) or None
        sources = (cli.get(setting.name), env, launchfile.get(setting.name))
        value = next((v for v in sources if v is not None), None)
        if value is None:
            continue

        try:
            values[setting.name] = setting.metadata["type"].convert(value, None, None)
        except click.BadParameter as e:
            raise ValueError(f"Invalid value for setting {setting.name}: {e.message}")

    return BetterLaunchSettings(**values)


_settings: BetterLaunchSettings = None


def init_settings(
    launchfile: dict[str, Any] = None, cli: dict[str, Any] = None
) -> BetterLaunchSettings:
    """Resolve the settings (see [resolve_settings][]) and make them the current settings.

    This should only be called by the main launchfile before anything has been launched.

    Returns
    -------
    BetterLaunchSettings
        The new current settings.
    """
    global _settings
    _settings = resolve_settings(launchfile, cli)
    return _settings


def get_settings() -> BetterLaunchSettings:
    """Get the current settings. If [init_settings][] has not been called yet, they will be resolved from env vars and defaults.

    Returns
    -------
    BetterLaunchSettings
        The current settings.
    """
    if _settings is None:
        init_settings()

    return _settings
