"""A tiny example program for ``edge-smith bench program``: counts words and sentences.

It can be measured two ways, both declared in ``config/programs.toml``:

* as a Python function (``word-stats``): edge-smith serves :func:`analyse` in its own
  process;
* as an executable (``word-stats-cli``): run as a script, it reads one JSON text per line
  on its standard input and writes one JSON result per line, flushing each answer.
"""

from __future__ import annotations

import json
import re
import sys

_WORD = re.compile(r"\w+", re.UNICODE)
_SENTENCE_END = re.compile(r"[.!?]+")


def analyse(text: str) -> dict[str, int]:
    """Return the number of words, sentences and characters of ``text``."""
    return {
        "words": len(_WORD.findall(text)),
        "sentences": max(1, len(_SENTENCE_END.findall(text))) if text.strip() else 0,
        "characters": len(text),
    }


def main() -> int:
    """Answer one JSON line per input line until the input ends."""
    for line in sys.stdin:
        if line.strip():
            print(json.dumps(analyse(json.loads(line))), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
