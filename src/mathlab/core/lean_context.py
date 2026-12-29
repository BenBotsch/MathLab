"""Context of a Lean target statement: what stands before its ``theorem`` (ARCH §16.1; F-04.20).

The ``lean_code`` of a statement is an optional context followed by one theorem signature::

    open Nat

    def IsSmall (n : Nat) : Prop := n < 2

    theorem small_zero : IsSmall 0

The context holds ``open`` lines, options, notation and definitions the signature needs. It is not
stored apart: it is part of ``lean_code``, so the statement hash (F-01.03), the cache key and the
archive cover it, and a person confirms it together with the signature (F-03.05).

``split_context`` is the only place that separates the two. It ignores comments and strings, so a
``theorem`` inside a comment is never taken for the target. A context must not contain

* ``theorem``, ``lemma``, ``axiom`` or ``sorry``: it would prove or assume something,
* ``import``: imports are a field of their own,
* ``namespace``: the theorem would get another name than its signature shows.

A reader that understands only the bare signature has to refuse a statement with context, because
definitions, notation and ``open`` can change what the signature means.
"""

import re
from collections.abc import Callable, Iterator

_PART = r"(?:«[^»]*»|[^\W\dλΠΣ][\w'!?]*)"
# Names are tokens of their own, so that the ``r`` or ``'`` at the end of one opens no literal. The
# same holds for operators that end in ``'``, such as ``f ⁻¹' s``: those of Lean and Mathlib, and
# any other symbol whose ``'`` is followed by a space.
_TOKEN = re.compile(
    rf"""
    (?P<comment>/-|--[^\n]*)
    |(?P<operator>''|⁻¹'|[\u00d7∘∑∏Σ⟧\]]'|[^\w\s"'(\[{{}}⟨,;:«]'(?=\s))
    |(?P<literal>'(?:\\(?:x[0-9a-fA-F]{{2}}|u[0-9a-fA-F]{{4}}|.)|[^\\'])'
        |r(?P<hashes>\#*)".*?"(?P=hashes))
    |(?P<string>"(?:\\.|[^"\\])*")
    |(?P<name>{_PART}(?:\.{_PART})*)
    |(?P<brace>[{{}}])
    """,
    re.DOTALL | re.VERBOSE,
)
# The string after one of these is interpolated: ``{…}`` in it holds code. Lean decides this in the
# parser, so a macro declared elsewhere is not known here and its string is read as a plain one.
_INTERPOLATING = frozenset(("s!", "m!", "f!", "println!", "dbg_trace", "throwError"))
_CHUNK = re.compile(r'(?:\\.|[^"\\{])*(["{])', re.DOTALL)  # text up to a hole or the end
_COMMENT_EDGE = re.compile(r"/-|-/")
_THEOREM = re.compile(r"^[ \t]*theorem\s", re.MULTILINE)
_FORBIDDEN = re.compile(r"(?<![\w.'])(theorem|lemma|axiom|sorry|import|namespace)(?![\w'])")
_COMMAND = re.compile(r"^(?=\S)", re.MULTILINE)
_SCOPED = re.compile(r"\sin\s*\Z")
_GAP = re.compile(r"[ \t]*(?:\0[ \t]*)+")  # removed comments, marked with NUL


def mask_comments(text: str) -> str:
    """``text`` with comments, strings and characters blanked; positions and lines stay.

    Code in the holes of an interpolated string stays.

    Raises:
        ValueError: If a block comment or an interpolated string is not terminated.
    """
    return _replace_tokens(text, lambda token: re.sub(r"[^\n]", " ", token))


def strip_comments(text: str) -> str:
    """``text`` without comments and without surrounding space; literals stay.

    A comment and the blanks around it become one space, so it still separates the tokens around
    it, and nothing at the end of a line.

    Raises:
        ValueError: If a block comment or an interpolated string is not terminated.
    """
    marked = _replace_tokens(
        text.replace("\0", " "), lambda token: "\0" if token.startswith(("--", "/-")) else token
    )

    def gap(found: re.Match[str]) -> str:
        return "" if marked[found.end() : found.end() + 1] in ("", "\r", "\n") else " "

    return _GAP.sub(gap, marked).strip()


def has_unknown_interpolation(text: str) -> bool:
    """Whether a macro not known here, such as ``own!``, may interpolate a string of ``text``.

    ``strip_comments`` could then take text of a string in a hole for a comment. A false alarm is
    possible, for example for ``xs.get! "{"``.

    Raises:
        ValueError: If a block comment or an interpolated string is not terminated.
    """
    return any(
        kind == "string" and before.endswith("!") and "{" in text[start:end]
        for start, end, kind, before in _tokens(text)
    )


def _replace_tokens(text: str, replacement: Callable[[str], str]) -> str:
    """``text`` with every comment and literal replaced by ``replacement`` of it.

    Of an interpolated string only the text is replaced; the code in its holes is read like any
    other code. ``«names»`` stay.
    """
    out: list[str] = []
    position = 0
    for start, end, kind, _ in _tokens(text):
        if kind in ("comment", "literal", "string", "chunk"):
            out += text[position:start], replacement(text[start:end])
            position = end
    out.append(text[position:])
    return "".join(out)


def _tokens(text: str) -> Iterator[tuple[int, int, str, str]]:
    """Start, end and kind of each token of ``_TOKEN``, and the name directly before it.

    Comments do not count as standing between a name and the next token. ``chunk`` is the text of
    an interpolated string up to a hole, between two holes or after the last one.
    """
    position = 0
    before = ""
    holes: list[int] = []  # open braces in each hole around ``position``
    while (token := _TOKEN.search(text, position)) is not None:
        start, end, kind = token.start(), token.end(), str(token.lastgroup)
        if text[position:start].strip():
            before = ""
        if kind == "string" and before in _INTERPOLATING:
            kind = "chunk"
        elif kind == "brace" and holes:
            if token[0] == "{":
                holes[-1] += 1
            elif holes[-1]:
                holes[-1] -= 1
            else:  # the hole ends, the text of its string goes on
                holes.pop()
                kind = "chunk"
        if kind == "chunk":
            edge = _CHUNK.match(text, start + 1)
            if edge is None:
                raise ValueError("unterminated interpolated string")
            end = edge.end()
            if edge[1] == "{":
                holes.append(0)
        elif token[0] == "/-":
            end = _comment_end(text, end)
        yield start, end, kind, before
        if kind != "comment":
            before = token[0] if kind == "name" else ""
        position = end
    if holes:
        raise ValueError("unterminated interpolated string")


def _comment_end(text: str, position: int) -> int:
    """Where the block comment opened before ``position`` ends; block comments nest."""
    depth = 1
    while depth:
        edge = _COMMENT_EDGE.search(text, position)
        if edge is None:
            raise ValueError("unterminated comment")
        depth += 1 if edge[0] == "/-" else -1
        position = edge.end()
    return position


def close_line_comment(text: str) -> str:
    """``text``, with a line break if a line comment could swallow what is appended (F-03.22).

    The last line is only searched for ``--``; a false alarm, such as ``--`` in a string,
    costs a line break.
    """
    return f"{text}\n" if "--" in text.rsplit("\n", 1)[-1] else text


def with_proof(statement: str, proof: str) -> str:
    """``statement := proof``, on a new line if a line comment could swallow the proof (F-03.22).

    A line break before ``:=`` never changes the meaning.
    """
    separator = " " if close_line_comment(statement) == statement else "\n"
    return f"{statement}{separator}:= {proof}"


def split_context(lean_code: str) -> tuple[str, str]:
    """Context and theorem signature of ``lean_code``; the context is empty if there is none.

    Raises:
        ValueError: If no line starts with ``theorem`` or the context contains something that does
            not belong there.
    """
    masked = mask_comments(lean_code)
    start = _THEOREM.search(masked)
    if start is None:
        raise ValueError("lean_code needs a line that starts with 'theorem <name>'")
    forbidden = _FORBIDDEN.search(masked, 0, start.start())
    if forbidden is not None:
        raise ValueError(f"the context before the theorem must not contain '{forbidden[1]}'")
    return lean_code[: start.start()].strip(), lean_code[start.start() :]


def join_source(context: str, statement: str) -> str:
    """``lean_code`` of ``statement`` below ``context``."""
    return f"{context}\n\n{statement}" if context else statement


def split_scoped(context: str) -> tuple[str, str]:
    """``context`` without its trailing ``... in`` commands, and those commands.

    ``open Real in`` and ``set_option o v in`` hold for the next command only. A source that puts
    several commands below the context has to repeat them before each one.
    """
    masked = mask_comments(context)
    cut = len(context)
    for command in reversed([m.start() for m in _COMMAND.finditer(masked)]):
        if _SCOPED.search(masked[command:cut]) is None:
            break
        cut = command
    return context[:cut].strip(), context[cut:].strip()


__all__ = [
    "close_line_comment",
    "has_unknown_interpolation",
    "join_source",
    "mask_comments",
    "split_context",
    "split_scoped",
    "strip_comments",
    "with_proof",
]
