"""BetterLaunch.find and load_params resolve files through the ament index. Requires a sourced
workspace with better_launch and demo_nodes_cpp installed."""

import os
import logging
from types import SimpleNamespace

import pytest
from ament_index_python.packages import get_package_prefix

from better_launch.launcher import BetterLaunch

from harness import TESTS_DIR


PACKAGE_DIR = TESTS_DIR.parent


@pytest.fixture
def bl():
    """A stand-in for the BetterLaunch instance, running from one of the example launchfiles."""
    fake = SimpleNamespace(
        logger=logging.getLogger("test_find"),
        launchfile=str(
            PACKAGE_DIR / "examples" / "python" / "01_basic_example.launch.py"
        ),
    )
    fake.find = lambda *args, **kwargs: BetterLaunch.find(fake, *args, **kwargs)
    fake.load_params = lambda *args, **kwargs: BetterLaunch.load_params(
        fake, *args, **kwargs
    )
    return fake


def test_package_resolves_to_its_prefix(bl):
    assert bl.find("better_launch") == str(
        os.path.realpath(get_package_prefix("better_launch"))
    )


def test_files_are_found_within_their_package(bl):
    path = bl.find("better_launch", "cube.sdf")
    assert os.path.basename(path) == "cube.sdf"
    assert os.path.isfile(path)


def test_executables_are_found_in_lib(bl):
    """This is how nodes are resolved."""
    path = bl.find("demo_nodes_cpp/lib", "talker")
    assert path.endswith(os.path.join("demo_nodes_cpp", "talker"))
    assert os.access(path, os.X_OK)


def test_subdir_narrows_the_search(bl):
    assert os.path.isfile(bl.find("better_launch", "cube.sdf", "examples"))
    with pytest.raises(ValueError):
        bl.find("better_launch", "cube.sdf", "lib")


def test_subdir_without_filename_returns_the_directory(bl):
    path = bl.find("better_launch", subdir="examples")
    assert os.path.isdir(path)
    assert os.path.basename(path) == "examples"


def test_absolute_filenames_are_returned_as_is(bl):
    assert bl.find("ignored", "/some/absolute/file.yaml") == "/some/absolute/file.yaml"


def test_package_defaults_to_the_launchfiles_package(bl):
    assert bl.find(None, "cube.sdf") == bl.find("better_launch", "cube.sdf")


@pytest.mark.parametrize(
    "args", [("better_launch", "does_not_exist.yaml"), ("no_such_package_xyz", "x")]
)
def test_missing_files_and_packages_raise(bl, args):
    with pytest.raises((ValueError, LookupError)):
        bl.find(*args)


def test_load_params_by_package(bl):
    assert bl.load_params("better_launch", "test_params.yaml") == {
        "/**/ros__parameters": {"always_around": True},
        "/test/param_node/ros__parameters": {"pleasure_to_bug_you": "orz"},
    }

    # Wildcard sections apply to every node
    assert bl.load_params(
        "better_launch", "test_params.yaml", qualifier="/test/param_node"
    ) == {
        "always_around": True,
        "ros__parameters": {"pleasure_to_bug_you": "orz"},
    }
