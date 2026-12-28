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
from collections.abc import Callable

_TOKEN = re.compile(r"/-|--[^\n]*|'\"'|\"(?:\\.|[^\"\\])*\"", re.DOTALL)
_COMMENT_EDGE = re.compile(r"/-|-/")
_THEOREM = re.compile(r"^[ \t]*theorem\s", re.MULTILINE)
_FORBIDDEN = re.compile(r"(?<![\w.'])(theorem|lemma|axiom|sorry|import|namespace)(?![\w'])")
_COMMAND = re.compile(r"^(?=\S)", re.MULTILINE)
_SCOPED = re.compile(r"\sin\s*\Z")
_GAP = re.compile(r"[ \t]*(?:\0[ \t]*)+")  # removed comments, marked with NUL


def mask_comments(text: str) -> str:
    """``text`` with comments and string literals blanked; positions and lines stay."""
    return _replace_tokens(text, lambda token: re.sub(r"[^\n]", " ", token))


def strip_comments(text: str) -> str:
    """``text`` without comments and without surrounding space; string literals stay.

    A comment and the blanks around it become one space, so it still separates the tokens around
    it, and nothing at the end of a line.

    Raises:
        ValueError: If a block comment is not terminated.
    """
    marked = _replace_tokens(
        text.replace("\0", " "), lambda token: "\0" if token.startswith(("--", "/-")) else token
    )

    def gap(found: re.Match[str]) -> str:
        return "" if marked[found.end() : found.end() + 1] in ("", "\r", "\n") else " "

    return _GAP.sub(gap, marked).strip()


def _replace_tokens(text: str, replacement: Callable[[str], str]) -> str:
    """``text`` with every comment and string literal replaced by ``replacement`` of it."""
    out: list[str] = []
    position = 0
    while (token := _TOKEN.search(text, position)) is not None:
        end = token.end()
        if token[0] == "/-":  # block comments nest
            depth = 1
            while depth:
                edge = _COMMENT_EDGE.search(text, end)
                if edge is None:
                    raise ValueError("unterminated comment")
                depth += 1 if edge[0] == "/-" else -1
                end = edge.end()
        out.append(text[position : token.start()])
        out.append(replacement(text[token.start() : end]))
        position = end
    out.append(text[position:])
    return "".join(out)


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
    "join_source",
    "mask_comments",
    "split_context",
    "split_scoped",
    "strip_comments",
    "with_proof",
]
