"""Local programs: measure any executable or Python function like an engine.

A program is declared in ``config/programs.toml`` and speaks a simple line protocol: it
reads one JSON value per line on its standard input and answers with one JSON value per
line on its standard output. A Python function is served by :mod:`.host`, a standalone
script run in a separate process, so its memory is measured on its own and a crash never
takes edge-smith down.
"""
