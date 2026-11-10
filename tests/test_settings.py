"""Tests for resolving better_launch's settings from CLI, env, launchfile and defaults."""

import logging

import click
import pytest

from better_launch.utils.settings import Colormode, resolve_settings
from better_launch.utils.click import get_click_bl_options, split_bl_settings


@pytest.mark.parametrize(
    "cli, env, launchfile, expected",
    [
        (30, "20", 10, 30),
        (None, "20", 10, 20),
        (None, None, 10, 10),
        (None, "", 10, 10),  # empty env vars are treated as unset
        (None, None, None, 0),
    ],
)
def test_priority(monkeypatch, cli, env, launchfile, expected):
    monkeypatch.delenv("BL_PRINT_LIMIT", raising=False)
    if env is not None:
        monkeypatch.setenv("BL_PRINT_LIMIT", env)

    settings = resolve_settings({"print_limit": launchfile}, {"print_limit": cli})
    assert settings.print_limit == expected


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("BL_SCREEN_LOG_LEVEL", "debug", logging.DEBUG),
        ("BL_SCREEN_LOG_LEVEL", "40", logging.ERROR),
        ("BL_COLORMODE", "rainbow", Colormode.RAINBOW),
        ("BL_COLORMODE", "2", Colormode.SOURCE),
        ("BL_UI", "yes", True),
        ("BL_USE_SIM_TIME", "0", False),
    ],
)
def test_env_conversion(monkeypatch, key, value, expected):
    monkeypatch.setenv(key, value)
    settings = resolve_settings()
    assert getattr(settings, key[3:].lower()) == expected


@pytest.mark.parametrize(
    "key, value",
    [("ui", "maybe"), ("colormode", "plaid"), ("colormode", 9), ("print_limit", "x")],
)
def test_invalid_values(key, value):
    with pytest.raises(ValueError, match=key):
        resolve_settings({key: value})


def test_cli_roundtrip(monkeypatch):
    monkeypatch.setenv("BL_PRINT_LIMIT", "20")

    def run(**kwargs):
        cli = split_bl_settings(kwargs)
        assert kwargs == {}
        return resolve_settings({"print_limit": 10, "ui": True}, cli)

    cmd = click.Command("test", callback=run, params=get_click_bl_options())
    settings = cmd.main(
        ["--bl-screen-log-level", "Warning", "--use-sim-time", "true"],
        standalone_mode=False,
    )

    assert settings.screen_log_level == logging.WARNING
    assert settings.use_sim_time is True
    assert settings.print_limit == 20
    assert settings.ui is True
