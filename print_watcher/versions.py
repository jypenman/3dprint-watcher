"""Spot different versions of one model from file names.

"lid_v2.stl", "Lid v3 (1).stl", "lid-final.stl" and "lid 2026-12-20.stl" all become "lid".
Bare trailing numbers ("panel_1", "panel_2") are NOT treated as versions, because those are
usually separate pieces of one set.
"""
from __future__ import annotations

import os
import re

_PATTERNS = [
    r"[\s_\-.]*\(\d+\)$",                                   # "(1)" from duplicate downloads
    r"[\s_\-.]+copy(\s*\d+)?$",                              # " copy", " copy 2"
    r"[\s_\-.]*(v|ver|version|rev|revision)[\s_\-.]?\d+([._]\d+)*[a-z]?$",  # v2, v1.3, rev3
    r"[\s_\-.]+r\d+[a-z]?$",                               # " r2" (needs a separator)
    r"[\s_\-.]+\d{4}[\-_.]?\d{2}[\-_.]?\d{2}$",               # dates 2026-12-20 / 20261220
    r"[\s_\-.]+(final|fixed|fix|new|old|updated|update|edit|edited|test|draft|alt|"
    r"small|smaller|big|bigger|large|larger|resized|scaled|tweaked|wip)$",
    r"[\s_\-.]+\d{1,3}\s*(%|pct|percent)$",                  # "80%"
]
_OUR_SUFFIX = re.compile(r"_ready(_plate\d+)?(_scaled\d+)?$", re.I)


def model_key(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0].strip().lower()
    stem = _OUR_SUFFIX.sub("", stem)
    prev = None
    while prev != stem:
        prev = stem
        for p in _PATTERNS:
            stem = re.sub(p, "", stem, flags=re.I).strip(" _-.")
    return stem or os.path.splitext(os.path.basename(path))[0].lower()


def group_key(path: str) -> str:
    """Versions only match inside the same folder."""
    return os.path.join(os.path.dirname(os.path.abspath(path)), model_key(path))
