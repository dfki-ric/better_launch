"""TOML substitutions: `${key}` lookups, `${env: ...}`, `${eval: ...}`, nesting and errors.
`${param: ...}` requires a running node and is not covered here."""

import pytest

from better_launch.toml.substitutions import (
    EvalMode,
    SubstitutionError,
    apply_substitutions,
)


def sub(value, context=None, eval_mode=EvalMode.NONE):
    return apply_substitutions(value, None, context or {}, eval_mode=eval_mode)


@pytest.mark.parametrize("value", ["", "plain text", "cost: $5", "{ open brace"])
def test_plain_strings_are_unchanged(value):
    assert sub(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "[{levelname}] {message}",
        '{"json": 1}',
        "a } b",
        'He said "hi"',
        "'quoted'",
        'a "b c" d',
    ],
)
def test_braces_and_quotes_outside_substitutions_are_text(value):
    assert sub(value) == value
    assert sub(f"${{x}} {value}", {"x": 1}) == f"1 {value}"


@pytest.mark.parametrize("value", [5, 2.5, True, [1, 2], {"a": 1}])
def test_pure_substitutions_keep_their_type(value):
    assert sub("${x}", {"x": value}) == value


def test_mixed_substitutions_become_strings():
    assert sub("a ${x} b ${y}", {"x": 5, "y": True}) == "a 5 b True"


def test_env(monkeypatch):
    monkeypatch.setenv("BL_TEST_SUB", "from env")
    monkeypatch.delenv("BL_TEST_UNSET", raising=False)

    assert sub("${env: BL_TEST_SUB}") == "from env"
    assert sub("${env: BL_TEST_UNSET fallback}") == "fallback"
    with pytest.raises(KeyError):
        sub("${env: BL_TEST_UNSET}")


def test_nested_substitutions_resolve_inner_first(monkeypatch):
    monkeypatch.setenv("BL_TEST_INNER", "resolved")
    assert sub("${env: ${name}}", {"name": "BL_TEST_INNER"}) == "resolved"
    assert sub('${env: "BL_TEST_${part}"}', {"part": "INNER"}) == "resolved"


def test_eval_is_disabled_by_default():
    with pytest.raises(RuntimeError):
        sub("${eval: 1 + 1}")


def test_eval_modes():
    assert sub("${eval: [1, 2]}", eval_mode=EvalMode.LITERAL) == [1, 2]
    with pytest.raises(ValueError):
        sub("${eval: 1 + x}", eval_mode=EvalMode.LITERAL)

    assert sub("${eval: ${x} * 2}", {"x": 5}, eval_mode=EvalMode.FULL) == 10


def test_custom_substitutions():
    handlers = {"upper:": lambda s: s.upper()}
    assert apply_substitutions("${upper: shout}", handlers) == "SHOUT"


def test_unknown_keys_are_rejected():
    with pytest.raises(SubstitutionError):
        sub("${missing}")
    with pytest.raises(SubstitutionError):
        sub("${}")


@pytest.mark.parametrize("value", ["${x", '${env: "unclosed}'])
def test_malformed_substitutions_are_rejected(value):
    with pytest.raises(ValueError):
        sub(value, {"x": 1})
