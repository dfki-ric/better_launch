"""TOML launchfiles run through `bl` with launch args, substitutions, conditions and children."""

import shutil
import signal

import pytest

from harness import launchfile, wait_until


BL = shutil.which("bl")

pytestmark = pytest.mark.skipif(BL is None, reason="bl script not on PATH")


def run_toml(launch, name: str, *args: str, expected: int) -> dict[str, dict]:
    """Run a TOML launchfile until `expected` probes are up, then stop it."""
    lp = launch(BL, launchfile(f"toml/{name}"), *args)
    wait_until(
        lambda: len(lp.events(event="up")) >= expected,
        30,
        lambda: lp.describe(),
    )
    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()
    return {e["fullname"]: e for e in lp.events(event="up")}


@pytest.mark.parametrize("enable", [True, False])
def test_basic_toml_launchfile(launch, enable):
    nodes = run_toml(
        launch, "basic.launch.toml", "--enable", str(enable).lower(), expected=3
    )

    assert set(nodes) == {
        "/toml_probe",
        "/enabled_probe" if enable else "/disabled_probe",
        "/toml_ns/grouped",
    }

    params = nodes["/toml_probe"]["params"]
    # Pure substitutions keep their type, mixed ones become strings
    assert params["count"] == 2
    assert params["label"] == "count is 2"
    assert params["doubled"] == 4
    assert params["from_env"] == "fallback"


def test_required_toml_args_are_enforced(launch):
    lp = launch(BL, launchfile("toml/basic.launch.toml"))
    assert lp.wait() != 0
    assert "Missing option '--enable'" in lp.output
    assert not lp.events(event="up")


@pytest.mark.xfail(
    strict=True,
    reason="_execute_toml.sanitize iterates the root table instead of the child, so comment "
    "keys in child tables are passed on as function arguments",
)
def test_comments_in_child_tables_are_ignored(launch):
    nodes = run_toml(launch, "child_comment.launch.toml", expected=1)
    assert set(nodes) == {"/commented/grouped"}
