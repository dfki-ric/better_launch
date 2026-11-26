from typing import Any, Type, Iterable, Callable, Literal, get_origin, get_args
from dataclasses import dataclass, fields
import click
import docstring_parser

from better_launch.utils.settings import (
    BetterLaunchSettings,
    setting_flag,
    setting_envvar,
)


@dataclass
class DeclaredArg:
    _undefined = object()

    name: str
    ptype: Type
    default: Any = _undefined
    description: str = None


def get_click_options(declared_args: Iterable[DeclaredArg]) -> list[click.Option]:
    options = []
    for arg in declared_args:
        if arg.default != DeclaredArg._undefined:
            default = arg.default
            required = False
        else:
            default = None
            required = True

        ptype = arg.ptype
        if get_origin(ptype) is Literal:
            ptype = click.Choice(get_args(ptype))

        options.append(
            click.Option(
                [f"--{arg.name}"],
                type=ptype,
                default=default,
                required=required,
                show_default=True,
                help=arg.description,
            )
        )

    return options


def get_click_bl_options() -> list[click.Option]:
    """Get the click options for better_launch's settings. Their values will be passed to the command callback as `bl_<setting>`, see [split_bl_settings][].

    Returns
    -------
    list[click.Option]
        One option per setting.
    """
    return [
        click.Option(
            [setting_flag(s), f"bl_{s.name}"],
            type=s.metadata["type"],
            # NOTE must be None so that only explicitly passed values override other sources
            default=None,
            help=f"{s.metadata['help']} (env: {setting_envvar(s)})",
        )
        for s in fields(BetterLaunchSettings)
    ]


def split_bl_settings(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Remove the values of the options from [get_click_bl_options][] from a command callback's kwargs.

    Returns
    -------
    dict[str, Any]
        The removed values keyed by setting name.
    """
    return {
        s.name: kwargs.pop(f"bl_{s.name}", None) for s in fields(BetterLaunchSettings)
    }


def get_command_help(docstring: str) -> str:
    """Extract the description from a launch function's docstring for use as a command's help text. Sections like `Parameters` are dropped, as they already appear as help for the individual options.

    Parameters
    ----------
    docstring : str
        The raw docstring.

    Returns
    -------
    str
        The short and long description separated by an empty line, or None if there is none.
    """
    if not docstring:
        return None

    parsed = docstring_parser.parse(docstring)
    parts = [p for p in (parsed.short_description, parsed.long_description) if p]
    return "\n\n".join(parts) or None


def get_click_launch_command(
    cmd_name: str,
    launch_func: Callable,
    options: Iterable[click.Option],
    cmd_help: str = None,
    *,
    allow_kwargs: bool = False,
) -> click.Command:
    click_cmd = click.Command(
        cmd_name, callback=launch_func, params=options, help=get_command_help(cmd_help)
    )

    if allow_kwargs:
        click_cmd.allow_extra_args = True
        click_cmd.ignore_unknown_options = True

    return click_cmd
