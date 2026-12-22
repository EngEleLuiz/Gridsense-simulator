"""Paths in generated text: always relative to the repository root, never an absolute local path.

Every message, draft, checklist, manifest or marker that names a file writes it through :func:`rel_path`, so that a file
generated on one machine carries nothing of that machine's folder layout. :func:`absolute_path_in` is the matching
detector used by the validators and the tests; :func:`scrub_paths` cleans a free-text message (for instance an exception
text) that may embed a path of the repository.
"""

from __future__ import annotations

import re
from pathlib import Path

# An absolute path starts a token: at the start of the text or after a space, quote, bracket, comma, semicolon or '='.
# Windows drive paths (either slash), UNC paths and the usual home / mount / temporary roots of POSIX systems are covered;
# a URL scheme such as https:// is not (its letter before the colon is preceded by letters, not by a boundary).
_BOUNDARY = r"(?:^|[\s\"'=(\[<,;])"
_ABSOLUTE = re.compile(
    _BOUNDARY + r"(?:[A-Za-z]:[\\/]|\\\\|/(?:mnt|home|Users|tmp|var|usr|opt|etc|root|private)/)"
    r"|file:///?")


def absolute_path_in(text: str) -> bool:
    """Whether ``text`` contains something that looks like an absolute local path or a ``file://`` URI."""
    return bool(_ABSOLUTE.search(text)) or bool(re.match(r"^/\S+/\S*$", text))


def rel_path(path: str | Path, root: str | Path) -> str:
    """``path`` relative to ``root`` with forward slashes; the file name alone when ``path`` is outside ``root``."""
    p = Path(path)
    try:
        rel = p.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return p.name
    return rel or "."


def scrub_paths(text: str, root: str | Path) -> str:
    """``text`` with every occurrence of the repository root (either slash type) removed, leaving relative paths."""
    base = Path(root).resolve()
    out = text
    for form in sorted({str(base), base.as_posix(), str(base).replace("\\", "\\\\")}, key=len, reverse=True):
        for sep in ("\\", "/"):
            out = out.replace(form + sep, "")
        out = out.replace(form, ".")
    return out


__all__ = ["absolute_path_in", "rel_path", "scrub_paths"]
