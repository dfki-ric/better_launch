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
    "dotted_and_quoted_keys": """
a.b.c = 1
"quoted.key" = 2
a."quoted.inner" = 3
bare-key_1 = 4
""",
    "comments_inside_multiline_arrays": """
values = [
    1,  # a comment
    # another comment
    2,
]
""",
    "arrays_of_tables": """
[[composer.children]]
func = "component"
name = "a"

[[composer.children]]
func = "component"
name = "b"

[[composer.children.nested]]
value = 1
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


@pytest.mark.parametrize(
    "text", ["[table", "just some words", 'key = "unterminated', "key = [1, 2"]
)
def test_invalid_toml_is_rejected(text):
    with pytest.raises(ValueError):
        loads(text)


def test_errors_report_the_original_line():
    with pytest.raises(ValueError, match="line 3"):
        loads("a = int\nb = 1\nc = 1 2\nd = 3")


@pytest.mark.parametrize(
    "name, cls",
    [("int", int), ("float", float), ("str", str), ("bool", bool), ("list", list)],
)
def test_bare_types_declare_required_args(name, cls):
    assert loads(f"arg = {name}") == {"arg": cls}
    assert loads(f"[t]\narg = {name}  # required") == {"t": {"arg": cls}}


def test_statements_inside_multiline_values_are_ignored():
    text = """
text = \"\"\"
# not a comment
[not.a.table]
key = bool
\"\"\"
values = [
    "# not a comment",
    # a comment that must not be attached to anything
]
after = bool
"""
    data = loads(text)
    assert data["text"] == "# not a comment\n[not.a.table]\nkey = bool\n"
    assert data["values"] == ["# not a comment"]
    assert data["after"] is bool
    assert not [k for k in data if k.startswith("__comment")]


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


def test_comments_in_arrays_of_tables_stay_with_their_element():
    data = loads(
        """# Docstring, otherwise the first comment would become it

# First child
[[composer.children]]
# First name
name = "a"

# Second child
[[composer.children]]
# Second name
name = "b"
"""
    )

    first, second = data["composer"]["children"]
    assert first == {
        "__comment__": "First child",
        "__comment_name__": "First name",
        "name": "a",
    }
    assert second == {
        "__comment__": "Second child",
        "__comment_name__": "Second name",
        "name": "b",
    }


def test_string_edge_cases_do_not_confuse_comment_tracking():
    text = "\n".join(
        [
            r"win = 'C:\dir\'",
            r'basic = "quote \" and backslash \\"',
            'multi = ["""a"""", 1]',
            "literal = '''b'''''",
            "",
            "# Describes next",
            "next = 1",
        ]
    )
    data = loads(text)
    assert without_comments(data) == tomllib.loads(text)
    assert data["__comment_next__"] == "Describes next"
