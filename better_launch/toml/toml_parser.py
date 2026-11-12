"""TOML parsing that keeps comments, since better_launch uses them as docstrings and help texts.

The actual parsing is done by tomllib. On top of that, comment blocks are associated with the keys
and tables they directly precede:

- `__comment__` at the root: the first comment block if it is followed by an empty line or the
  first table header
- `__comment__` in a table: the comment block directly above the table's header
- `__comment_<key>__`: the comment block directly above a key, stored next to that key

In addition, `key = <type>` where type is one of int, float, str, bool, list or dict assigns the
type itself. better_launch uses this to declare required launch arguments.
"""

from typing import Any

try:
    import tomllib
except ImportError:
    # Python < 3.11, e.g. ROS2 Humble
    import tomli as tomllib


_bare_types = {t.__name__: t for t in (int, float, str, bool, list, dict)}


def _type_placeholder(name: str) -> str:
    return f"__better_launch_type_{name}__"


def _path_of(statement: str) -> list[str]:
    """Return the key path defined by a single TOML statement like `a."b.c" = 0` or `[[a.b]]`."""
    node = tomllib.loads(statement)
    path = []
    while True:
        if isinstance(node, list):
            node = node[-1]
        if not isinstance(node, dict) or not node:
            return path
        key, node = next(iter(node.items()))
        path.append(key)


# Multiline delimiters come first so that they take precedence when matching
_string_delims = ('"""', "'''", '"', "'")
_multiline_delims = ('"""', "'''")
# Only basic (double quoted) strings support escape sequences, literal strings don't
_escaping_delims = ('"""', '"')


class _LineScanner:
    """Tracks multiline strings and arrays so that only lines starting a new statement are
    inspected."""

    def __init__(self):
        self.string_delim: str = None
        self.depth = 0

    @property
    def at_statement_start(self) -> bool:
        return self.string_delim is None and self.depth == 0

    def scan(self, text: str) -> None:
        i = 0
        while i < len(text):
            if self.string_delim:
                i = self._scan_string(text, i)
                continue

            if text[i] == "#":
                break

            delim = next((d for d in _string_delims if text.startswith(d, i)), None)
            if delim:
                self.string_delim = delim
                i += len(delim)
                continue

            if text[i] in "[{":
                self.depth += 1
            elif text[i] in "]}":
                self.depth -= 1
            i += 1

        # Single line strings cannot continue on the next line, tomllib will report this
        if self.string_delim not in (None, *_multiline_delims):
            self.string_delim = None

    def _scan_string(self, text: str, i: int) -> int:
        """Advance within the current string and return the next index to look at."""
        delim = self.string_delim

        if delim in _escaping_delims and text[i] == "\\":
            return i + 2

        if not text.startswith(delim, i):
            return i + 1

        i += len(delim)
        self.string_delim = None

        # Multiline strings may end with up to two additional quotes, e.g. """a"""" is 'a"'
        if delim in _multiline_delims:
            for _ in range(2):
                if text.startswith(delim[0], i):
                    i += 1
        return i


def _split_key_value(line: str) -> tuple[str, str]:
    """Split a key-value line at the first '=' that is not part of a quoted key."""
    quote = None
    for i, c in enumerate(line):
        if quote:
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "=":
            return line[:i], line[i + 1 :]
    return line, ""


def loads(text: str) -> dict[str, Any]:
    """Parse TOML text into a dict, keeping comments and bare types (see module docs).

    Parameters
    ----------
    text : str
        The TOML content.

    Returns
    -------
    dict[str, Any]
        The parsed content.

    Raises
    ------
    tomllib.TOMLDecodeError
        If the text is not valid TOML. This is a subclass of ValueError.
    """
    lines = text.splitlines()
    scanner = _LineScanner()

    # Comments are applied after parsing. Each is stored together with the path to the table it
    # belongs to, where arrays of tables also need the index of the element.
    comments: list[tuple[list[tuple[str, int]], str, str]] = []
    pending: list[str] = []
    root_comment: str = None
    seen_table = False
    table_nav: list[tuple[str, int]] = []
    # How many elements each array of tables has so far
    aot_lengths: dict[tuple[str, ...], int] = {}

    def take_root_comment() -> None:
        nonlocal root_comment
        if pending and root_comment is None and not seen_table:
            root_comment = "\n".join(pending)
            pending.clear()

    def take_comment(nav: list[tuple[str, int]], key: str) -> None:
        if pending:
            comments.append((nav, key, "\n".join(pending)))
            pending.clear()

    for idx, raw in enumerate(lines):
        if not scanner.at_statement_start:
            scanner.scan(raw)
            continue

        line = raw.strip()

        if not line:
            take_root_comment()
            pending.clear()
        elif line.startswith("#"):
            pending.append(line[1:].strip())
        elif line.startswith("["):
            take_root_comment()
            seen_table = True

            try:
                path = _path_of(line)
            except tomllib.TOMLDecodeError:
                # Invalid header, parsing the whole text below will report it with its line
                path = []

            if line.startswith("[["):
                key = tuple(path)
                aot_lengths[key] = aot_lengths.get(key, 0) + 1
                # Nested arrays of tables start over in the new element
                for other in list(aot_lengths):
                    if len(other) > len(key) and other[: len(key)] == key:
                        del aot_lengths[other]

            table_nav = [
                (seg, aot_lengths.get(tuple(path[: i + 1]), 0) - 1)
                for i, seg in enumerate(path)
            ]
            take_comment(table_nav, "__comment__")
            scanner.scan(line)
        else:
            key_text, value_text = _split_key_value(line)
            value = value_text.split("#", 1)[0].strip()
            if value in _bare_types:
                lines[idx] = f'{key_text}= "{_type_placeholder(value)}"'
            else:
                scanner.scan(value_text)

            try:
                key_path = _path_of(key_text + "= 0")
            except tomllib.TOMLDecodeError:
                # Invalid key, tomllib will report this below
                key_path = []

            if key_path:
                nav = table_nav + [(seg, -1) for seg in key_path[:-1]]
                take_comment(nav, f"__comment_{key_path[-1]}__")

    data = tomllib.loads("\n".join(lines))

    placeholders = {_type_placeholder(name): t for name, t in _bare_types.items()}

    def restore_types(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: restore_types(v) for k, v in node.items()}
        if isinstance(node, list):
            return [restore_types(v) for v in node]
        if isinstance(node, str):
            return placeholders.get(node, node)
        return node

    data = restore_types(data)

    for nav, key, comment in comments:
        node = data
        for seg, index in nav:
            node = node[seg]
            # Index is -1 for regular tables, which are dicts
            if isinstance(node, list):
                node = node[index]
        node[key] = comment

    if root_comment is not None:
        data["__comment__"] = root_comment

    return data


def load(path: str) -> dict[str, Any]:
    """Parse a TOML file into a dict, keeping comments and bare types (see [loads][])."""
    with open(path, encoding="utf-8") as f:
        return loads(f.read())
