"""Sort an opening into a role family, tracks and a seniority with the rules in
roles.toml. PURE, deterministic and free (no LLM): the same title always lands in the
same family, and a rule change is a file edit plus `make openings-rederive`."""

import re
from dataclasses import dataclass

from app.openings.config import RolesFile


@dataclass(frozen=True)
class Classification:
    role_family: str
    tracks: tuple[str, ...]
    seniority: str
    mentions_mba: bool | None  # None: no description to read yet


def _words(patterns: tuple[str, ...]) -> re.Pattern[str] | None:
    if not patterns:
        return None
    # \b on both sides, except where the pattern itself ends in a non-word char (".net", "fp&a").
    body = "|".join(f"(?:{p})" for p in patterns)
    return re.compile(rf"(?<![\w]){'(?:' + body + ')'}(?![\w])", re.I)


@dataclass(frozen=True)
class _Compiled:
    families: tuple[tuple[str, tuple[str, ...], re.Pattern[str] | None], ...]
    levels: tuple[tuple[str, re.Pattern[str] | None], ...]
    mba: re.Pattern[str] | None
    other: tuple[str, tuple[str, ...]]


_COMPILED: dict[int, tuple[RolesFile, _Compiled]] = {}


def _compile(roles: RolesFile) -> _Compiled:
    """Compiled once per loaded rules file (keyed by identity; the file object is kept
    alive here so its id can't be reused)."""
    hit = _COMPILED.get(id(roles))
    if hit is not None and hit[0] is roles:
        return hit[1]
    if len(_COMPILED) > 8:
        _COMPILED.clear()
    compiled = _Compiled(
        families=tuple((f.key, f.tracks, _words(f.patterns)) for f in roles.family),
        levels=tuple((s.key, _words(s.patterns)) for s in roles.seniority),
        mba=_words(roles.mba.patterns),
        other=(roles.other.key, roles.other.tracks),
    )
    _COMPILED[id(roles)] = (roles, compiled)
    return compiled


def _family(compiled: _Compiled, text: str) -> tuple[str, tuple[str, ...]] | None:
    for key, tracks, pattern in compiled.families:
        if pattern is not None and pattern.search(text):
            return key, tracks
    return None


def classify(
    roles: RolesFile, title: str, department: str | None = None, description: str | None = None
) -> Classification:
    compiled = _compile(roles)
    # "IN_Manager_SAP MM_Advisory_Pune" (PwC): underscores are word characters to a regex.
    title = title.replace("_", " ")
    department = department.replace("_", " ") if department else department
    family = _family(compiled, title) or (_family(compiled, department) if department else None)
    key, tracks = family or compiled.other
    level = compiled.levels[-1][0]
    for level_key, pattern in compiled.levels:
        if pattern is not None and pattern.search(title):
            level = level_key
            break
    mentions_mba: bool | None = None
    if compiled.mba is not None:
        if compiled.mba.search(title):
            mentions_mba = True
        elif description:
            mentions_mba = bool(compiled.mba.search(description))
    return Classification(key, tracks, level, mentions_mba)
