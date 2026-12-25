"""Reads a prompt the way ``DATA_RULE`` tells a model to read it (F-24.05).

A test uses ``outside_data`` to show that external text reaches a prompt only inside a marked
block: whatever is left once the blocks are cut out is what a model may take as instructions.
"""

import re

from mathlab.untrusted import CLOSE, OPEN

_BLOCK = re.compile(
    rf"{re.escape(OPEN)} kind=(?P<kind>\S+) source=\S+ id=(?P<id>[0-9a-f]{{16}})>>>\n"
    rf".*?\n{re.escape(CLOSE)} id=(?P=id)>>>",
    re.DOTALL,
)


def outside_data(prompt: str) -> str:
    """``prompt`` with every marked block replaced by ``[data: <kind>]``."""
    return _BLOCK.sub(lambda m: f"[data: {m['kind']}]", prompt)


def inside_data(prompt: str) -> str:
    """The text of all marked blocks of ``prompt``, one block after the other."""
    return "\n".join(m.group(0) for m in _BLOCK.finditer(prompt))
