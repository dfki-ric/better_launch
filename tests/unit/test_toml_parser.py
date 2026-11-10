"""better_launch ships its own TOML parser in order to keep comments. For standard TOML it must
produce exactly what the standard library parser produces."""

import tomllib

import pytest

from better_launch.toml.toml_parser import loads


def without_comments(data):
    if isinstance(data, dict):
        return {
            k: without_comments(v)
            for k, v in data.items()
            if not (k.startswith("__comment") and k.endswith("__"))
        }
    if isinstance(data, list):
        return [without_comments(v) for v in data]
    return data


STANDARD_TOML = {
    "basic_strings": r"""
a = "hello"
b = "tab\tnewline\nquote\"backslash\\"
c = "unicode \u00e9"
d = ""
""",
    "literal_strings": r"""
path = 'C:\Users\nodes'
quoted = 'say "hi"'
""",
    "multiline_strings": '''
basic = """
first
second"""
literal = \'\'\'
raw \\n stays\'\'\'
''',
    "integers": """
dec = 42
neg = -17
plus = +5
underscored = 1_000_000
hex = 0xff
bin = 0b101
""",
    "floats": """
a = 1.5
b = -0.25
c = 1e3
d = 6.02e23
e = 1_000.5
f = inf
g = -inf
""",
    "booleans": """
yes = true
no = false
""",
    "arrays": """
empty = []
ints = [1, 2, 3]
nested = [[1, 2], ["a", "b"]]
multiline = [
    1,
    2,
]
""",
    "inline_tables": """
point = { x = 1, y = 2 }
nested = { inner = { value = "deep" }, list = [1, 2] }
empty = {}
""",
    "tables": """
top = 1

[server]
host = "localhost"
port = 8080

[server.tls]
enabled = true

[client]
name = "c"
""",
    "dotted_and_bare_keys": """
a.b.c = 1
bare-key_1 = 3
""",
    "comments": """
# a comment
key = "value # not a comment"  # a comment
other = 1 # another comment
""",
}


@pytest.mark.parametrize("name", STANDARD_TOML)
def test_matches_standard_library(name):
    text = STANDARD_TOML[name]
    assert without_comments(loads(text)) == tomllib.loads(text)


@pytest.mark.xfail(
    strict=True,
    reason="arrays of tables are documented for children but the parser rejects them",
)
def test_arrays_of_tables():
    text = """
[[composer.children]]
func = "component"
name = "a"

[[composer.children]]
func = "component"
name = "b"
"""
    assert without_comments(loads(text)) == tomllib.loads(text)


@pytest.mark.xfail(
    strict=True, reason="a comment inside a multiline array garbles the value"
)
def test_comments_inside_multiline_arrays():
    text = """
values = [
    1,  # a comment
    2,
]
"""
    assert without_comments(loads(text)) == tomllib.loads(text)


@pytest.mark.xfail(strict=True, reason="quoted keys are split on dots like dotted keys")
def test_quoted_keys_containing_dots():
    text = '"quoted.key" = 2'
    assert without_comments(loads(text)) == tomllib.loads(text)


@pytest.mark.parametrize("text", ["[table", "just some words"])
def test_invalid_toml_is_rejected(text):
    with pytest.raises(ValueError):
        loads(text)


@pytest.mark.xfail(
    strict=True,
    reason="values that cannot be parsed silently become strings, so typos go unnoticed",
)
@pytest.mark.parametrize("text", ['key = "unterminated', "key = [1, 2"])
def test_malformed_values_are_rejected(text):
    with pytest.raises(ValueError):
        loads(text)


@pytest.mark.parametrize(
    "name, cls", [("int", int), ("float", float), ("str", str), ("bool", bool)]
)
def test_bare_types_declare_required_args(name, cls):
    assert loads(f"arg = {name}") == {"arg": cls}


def test_comments_are_kept_as_docstrings():
    data = loads(
        """# The launchfile docstring
# spans two lines

# Describes the argument
arg = 1

# Describes the table
[table]
# Describes the key
key = 2
"""
    )

    assert data["__comment__"] == "The launchfile docstring\nspans two lines"
    assert data["__comment_arg__"] == "Describes the argument"
    assert data["table"]["__comment__"] == "Describes the table"
    assert data["table"]["__comment_key__"] == "Describes the key"
