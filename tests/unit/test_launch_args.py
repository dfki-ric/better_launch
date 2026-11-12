"""Launch arguments are derived from the launch function's signature: types, defaults, required
args and help texts. Values arriving from ROS2 (always strings) are converted to the declared
types."""

import inspect
from types import SimpleNamespace
from typing import Literal

import click
import pytest

from better_launch.wrapper import _get_declared_args, _convert_launch_arg
from better_launch.declarative import include_toml
from better_launch.utils.click import DeclaredArg, get_click_options, get_command_help
from better_launch.utils.introspection import get_launchfunc_signature_from_file

from harness import launchfile


def declared(func) -> dict[str, DeclaredArg]:
    args = _get_declared_args(inspect.signature(func), func.__doc__)
    return {a.name: a for a in args}


def parse(func, *argv: str) -> dict:
    """Parse argv with the click options generated for func's signature."""
    options = get_click_options(
        _get_declared_args(inspect.signature(func), func.__doc__)
    )
    cmd = click.Command("test", params=options, callback=lambda **kw: kw)
    return cmd.main(list(argv), standalone_mode=False)


def launch_func(
    required: int,
    annotated: float = 1.0,
    inferred=5,
    nothing=None,
    mode: Literal["a", "b"] = "a",
):
    """A launch function.

    Parameters
    ----------
    required : int
        A required argument.
    annotated : float
        An annotated argument.
    """


def test_types_and_defaults_are_taken_from_the_signature():
    args = declared(launch_func)

    assert args["required"].ptype is int
    assert args["required"].default is DeclaredArg._undefined
    assert args["annotated"].ptype is float
    assert args["annotated"].default == 1.0
    assert args["inferred"].ptype is int
    assert args["nothing"].default is None


def test_var_args_are_not_launch_args():
    def func(a: int = 1, *args, **kwargs):
        pass

    assert list(declared(func)) == ["a"]


def test_descriptions_are_taken_from_the_docstring():
    args = declared(launch_func)
    assert args["required"].description == "A required argument."
    assert args["annotated"].description == "An annotated argument."


def test_command_help_is_the_docstring_description():
    assert get_command_help(launch_func.__doc__) == "A launch function."
    assert get_command_help("Short.\n\nLong text.") == "Short.\n\nLong text."
    assert get_command_help(None) is None


def test_string_annotations_are_resolved():
    sig = inspect.Signature(
        [
            inspect.Parameter(
                "x", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation="int"
            ),
            inspect.Parameter(
                "y", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation="bool"
            ),
        ]
    )
    args = {a.name: a for a in _get_declared_args(sig, None)}
    assert args["x"].ptype is int
    assert args["y"].ptype is bool


def test_cli_parsing():
    kwargs = parse(launch_func, "--required", "3", "--annotated", "2", "--mode", "b")
    assert kwargs == {
        "required": 3,
        "annotated": 2.0,
        "inferred": 5,
        "nothing": None,
        "mode": "b",
    }


@pytest.mark.parametrize(
    "argv", [[], ["--required", "x"], ["--required", "1", "--mode", "c"]]
)
def test_cli_rejects_invalid_args(argv):
    with pytest.raises(click.UsageError):
        parse(launch_func, *argv)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("true", True),
        ("False", False),
        (" YES ", True),
        ("off", False),
        ("1", True),
        ("0", False),
        (True, True),
    ],
)
def test_ros2_bool_conversion(value, expected):
    assert _convert_launch_arg(value, bool) is expected


def test_ros2_bool_conversion_rejects_garbage():
    with pytest.raises(ValueError):
        _convert_launch_arg("maybe", bool)


@pytest.mark.parametrize(
    "value, ptype, expected",
    [
        ("5", int, 5),
        ("[1, 2]", list, [1, 2]),
        ("{'a': 1}", None, {"a": 1}),
        ("/some/path", str, "/some/path"),
        ("hello world", None, "hello world"),
    ],
)
def test_ros2_value_conversion(value, ptype, expected):
    assert _convert_launch_arg(value, ptype) == expected


@pytest.mark.parametrize(
    "value, ptype, expected",
    [
        ("42", str, "42"),
        ("True", str, "True"),
        ("[1]", str, "[1]"),
        ("3", float, 3.0),
        ("1e3", float, 1000.0),
        (" 7 ", int, 7),
        ("b", Literal["a", "b"], "b"),
        ("2", Literal[1, 2], 2),
    ],
)
def test_ros2_conversion_respects_declared_type(value, ptype, expected):
    res = _convert_launch_arg(value, ptype)
    assert res == expected and type(res) is type(expected)


@pytest.mark.parametrize(
    "value, ptype",
    [("x", int), ("3.5", int), ("many", float), ("c", Literal["a", "b"])],
)
def test_ros2_conversion_rejects_invalid_values(value, ptype):
    with pytest.raises(ValueError):
        _convert_launch_arg(value, ptype)


def test_static_parser_matches_runtime_signature():
    """bl reads launch args without executing the launchfile."""
    name, sig, doc = get_launchfunc_signature_from_file(launchfile("entry.launch.py"))
    args = {a.name: a for a in _get_declared_args(sig, doc)}

    assert name == "main"
    assert {k: (a.ptype, a.default) for k, a in args.items()} == {
        "name": (str, "entry"),
        "count": (int, 1),
        "flag": (bool, False),
    }
    assert args["count"].description == "How many things to count."


STATIC_SOURCE = """
import functools
from typing import Literal


@functools.lru_cache()
def helper():
    pass


@DECORATOR
def main(
    required: int,
    offset=-1,
    items=[1, 2],
    mode: Literal["x", "y"] = "x",
    path: str = "/tmp",
    *,
    kw_required: float,
    kw: bool = False,
):
    \"\"\"A launch function.

    Parameters
    ----------
    mode : str
        Which mode to use.
    \"\"\"
"""


@pytest.mark.parametrize(
    "decorator",
    ["launch_this", "launch_this(ui=True)", "bl.launch_this", "bl.launch_this()"],
)
def test_static_parser_matches_runtime(tmp_path, decorator):
    """bl's static parser must declare the same args as the launch function itself."""
    source = STATIC_SOURCE.replace("DECORATOR", decorator)
    path = tmp_path / "test.launch.py"
    path.write_text(source)

    name, sig, doc = get_launchfunc_signature_from_file(str(path))
    static = _get_declared_args(sig, doc)

    def launch_this(func=None, **kwargs):
        return func if func else lambda f: f

    namespace = {
        "launch_this": launch_this,
        "bl": SimpleNamespace(launch_this=launch_this),
    }
    exec(source, namespace)
    func = namespace["main"]
    runtime = _get_declared_args(inspect.signature(func), func.__doc__)

    assert name == "main"
    assert static == runtime


def test_included_toml_requires_its_required_args(tmp_path):
    path = tmp_path / "child.launch.toml"
    path.write_text("required = int\n")
    with pytest.raises(ValueError, match="required"):
        include_toml(str(path), {"unrelated": 1})
