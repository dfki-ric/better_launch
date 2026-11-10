"""Launch arguments are declared by the launch function's signature and work the same no matter
how the launchfile is started: directly, through `bl`, or through `ros2 launch`."""

import shutil
import signal

import pytest

from harness import PYTHON, launchfile


BL = shutil.which("bl")
ROS2 = shutil.which("ros2")


def run_args(launch, *args: str, env: dict = None):
    lp = launch(PYTHON, launchfile("args.launch.py"), *args, env=env)
    code = lp.wait()
    return lp, code


def test_defaults_and_typed_values(launch):
    lp, code = run_args(launch, "--name", "bob")
    assert code == 0, lp.output

    event = lp.events(event="args")[0]
    assert event["args"] == {
        "name": "bob",
        "count": 3,
        "ratio": 0.5,
        "flag": False,
        "mode": "fast",
    }
    assert event["launch_args"] == event["args"]


def test_cli_values_are_converted_to_declared_types(launch):
    lp, code = run_args(
        launch,
        "--name",
        "42",
        "--count",
        "7",
        "--ratio",
        "2",
        "--flag",
        "true",
        "--mode",
        "slow",
    )
    assert code == 0, lp.output

    event = lp.events(event="args")[0]
    assert event["args"] == {
        "name": "42",
        "count": 7,
        "ratio": 2.0,
        "flag": True,
        "mode": "slow",
    }
    assert event["types"] == {
        "name": "str",
        "count": "int",
        "ratio": "float",
        "flag": "bool",
        "mode": "str",
    }


@pytest.mark.parametrize(
    "args, error",
    [
        ([], "Missing option '--name'"),
        (["--name", "x", "--count", "many"], "'many' is not a valid integer"),
        (["--name", "x", "--mode", "medium"], "'medium' is not one of"),
    ],
)
def test_invalid_arguments_are_rejected(launch, args, error):
    lp, code = run_args(launch, *args)
    assert code != 0
    assert error in lp.output
    assert not lp.events(event="args")


@pytest.mark.xfail(
    strict=True,
    reason="launch_this passes a parsed Docstring object as click help text, which crashes",
)
def test_help_is_generated_from_signature_and_docstring(launch):
    lp, code = run_args(launch, "--help")
    assert code == 0

    for text in (
        "Reports its launch arguments.",
        "--name",
        "Who to greet.",
        "--count",
        "fast|slow",
        "--bl-print-limit",
    ):
        assert text in lp.output, text


@pytest.mark.xfail(
    strict=True,
    reason="**kwargs is declared as a required '--kwargs' option",
)
def test_extra_kwargs_are_passed_through(launch):
    lp = launch(
        PYTHON,
        launchfile("kwargs.launch.py"),
        "--known",
        "2",
        "--extra_int",
        "5",
        "--extra_str",
        "hello",
    )
    assert lp.wait() == 0, lp.output

    event = lp.events(event="args")[0]
    assert event["known"] == 2
    assert event["extra"] == {"extra_int": 5, "extra_str": "hello"}


@pytest.mark.parametrize(
    "env, cli, expected",
    [
        ({}, [], 10),
        ({"BL_PRINT_LIMIT": "20"}, [], 20),
        ({"BL_PRINT_LIMIT": "20"}, ["--bl-print-limit", "30"], 30),
    ],
)
def test_settings_priority_cli_over_env_over_launchfile(launch, env, cli, expected):
    lp, code = run_args(launch, "--name", "x", *cli, env=env)
    assert code == 0, lp.output
    assert lp.events(event="args")[0]["print_limit"] == expected


def run_entry(launch, *cmd: str) -> dict:
    """Run entry.launch.py through the given command, then stop it and return its report."""
    lp = launch(*cmd)
    args = lp.wait_for_event(timeout=30, event="args")
    lp.wait_for_event(event="up", fullname="/" + args["args"]["name"])

    lp.signal(signal.SIGINT)
    lp.wait()
    assert lp.events(event="stopped", fullname="/" + args["args"]["name"])
    lp.wait_for_no_processes()
    return args


@pytest.mark.skipif(BL is None, reason="bl script not on PATH")
def test_bl_forwards_launch_args_and_settings(launch):
    event = run_entry(
        launch,
        BL,
        launchfile("entry.launch.py"),
        "--name",
        "via_bl",
        "--count",
        "5",
        "--flag",
        "true",
        "--bl-print-limit",
        "30",
    )
    assert event["args"] == {"name": "via_bl", "count": 5, "flag": True}
    assert event["print_limit"] == 30


@pytest.mark.skipif(BL is None, reason="bl script not on PATH")
def test_bl_help_shows_launch_args(launch):
    lp = launch(BL, launchfile("entry.launch.py"), "--help")
    assert lp.wait() == 0, lp.output
    for text in ("Reports its launch arguments", "--count", "How many things to count"):
        assert text in lp.output, text


@pytest.mark.skipif(BL is None, reason="bl script not on PATH")
@pytest.mark.xfail(
    strict=True,
    reason="bl's static signature parser fails on parameters without a default",
)
def test_bl_runs_launchfiles_with_required_args(launch):
    lp = launch(BL, launchfile("args.launch.py"), "--name", "required")
    assert lp.wait() == 0, lp.output
    assert lp.events(event="args")[0]["args"]["name"] == "required"


@pytest.mark.skipif(ROS2 is None, reason="ros2 CLI not on PATH")
def test_ros2_launch_runs_better_launch_files(launch):
    # Run the ros2 script with our interpreter, its shebang may point to a different python
    event = run_entry(
        launch,
        PYTHON,
        ROS2,
        "launch",
        launchfile("entry.launch.py"),
        "name:=from_ros2",
        "count:=5",
        "flag:=true",
    )
    assert event["args"] == {"name": "from_ros2", "count": 5, "flag": True}
