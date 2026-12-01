"""Describe the *shape* of landed API payloads without leaking personal data.

The repo is public, so this output (printed in Actions logs) must never contain player names,
ids or decklist URLs. Strategy:
  * print key paths, JSON types and occurrence counts, never raw string values
  * string values are shown only for an allowlist of non-personal keys, and `winner` only when
    it is a sentinel like "Draw"/"Bye"
  * dicts that look like maps (dynamic keys such as card names) are collapsed to `{*}`
  * a path whose keys vary a lot between objects (e.g. keyed by player) is treated as a map too
  * a key is printed only if it is identifier-like and recurs (>= 3 instances and >= 20% of the
    objects at that path); rare keys could be names, so they become `{rare}`
  * lists are summarised as `[]` with their items merged
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

# Values safe to print verbatim: they describe the event, not a person.
SAFE_STRING_KEYS = {
    "game",
    "format",
    "status",
    "round",
    "type",
    "tournamentStatus",
    # decklist cache: round labels ("Round 1"), game scores ("2-1-0") or placings, format names
    "RoundName",
    "Result",
    "Formats",
}
SENTINEL_WINNERS = {"draw", "bye", "", "tie"}
MAX_EXAMPLES = 4
MIN_KEY_INSTANCES = 3
MIN_KEY_RATIO = 0.2
# a path is a map if it has seen > DIVERSITY x (avg keys per object) distinct keys
DIVERSITY = 2.0
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")


def _is_map(d: dict) -> bool:
    """Heuristic: dynamic-key dicts (card names, player names) vs fixed-field records."""
    if len(d) > 15:
        return True
    return any((" " in k) or ("," in k) or ("'" in k) for k in d)


def _type(v: object) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    return "object"


def _key_stats(payloads: list[dict], is_map) -> tuple[dict, dict]:
    """Per raw path: number of record-like objects, and how often each key appears."""
    objects_at: dict[str, int] = defaultdict(int)
    key_count: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    def count(v: object, raw: str) -> None:
        if isinstance(v, dict):
            if is_map(v, raw):
                for child in v.values():
                    count(child, f"{raw}.{{*}}")
            else:
                objects_at[raw] += 1
                for k, child in v.items():
                    key_count[raw][k] += 1
                    count(child, f"{raw}.{k}")
        elif isinstance(v, list):
            for child in v:
                count(child, f"{raw}[]")

    for p in payloads:
        count(p, "$")
    return objects_at, key_count


def describe(payloads: Iterable[dict]) -> str:
    payloads = list(payloads)

    # Pass 0: find paths whose keys vary too much between objects to be fixed fields.
    # Raw paths may contain names; they are only used for lookups, never printed.
    objects_at, key_count = _key_stats(payloads, lambda d, raw: _is_map(d))
    diverse = {
        raw
        for raw, keys in key_count.items()
        if len(keys) > DIVERSITY * (sum(keys.values()) / max(objects_at[raw], 1))
    }

    def is_map(d: dict, raw: str) -> bool:
        return _is_map(d) or raw in diverse

    # Pass 1: key frequencies with diverse paths collapsed.
    objects_at, key_count = _key_stats(payloads, is_map)

    def shown_key(raw: str, k: str) -> str:
        n = key_count[raw][k]
        frequent = n >= MIN_KEY_INSTANCES and n / max(objects_at[raw], 1) >= MIN_KEY_RATIO
        return k if (_IDENT.match(k) and frequent) else "{rare}"

    # Pass 2: record types and safe examples under the redacted display path.
    types: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    examples: dict[str, set[str]] = defaultdict(set)

    def walk(v: object, raw: str, shown: str, key: str | None) -> None:
        types[shown][_type(v)] += 1
        if isinstance(v, dict):
            if is_map(v, raw):
                for child in v.values():
                    walk(child, f"{raw}.{{*}}", f"{shown}.{{*}}", None)
            else:
                for k, child in v.items():
                    sk = shown_key(raw, k)
                    walk(child, f"{raw}.{k}", f"{shown}.{sk}", None if sk == "{rare}" else k)
        elif isinstance(v, list):
            for child in v:
                walk(child, f"{raw}[]", f"{shown}[]", key)
        elif key is None or len(examples[shown]) >= MAX_EXAMPLES:
            return
        elif isinstance(v, str):
            if key in SAFE_STRING_KEYS or (key == "winner" and v.lower() in SENTINEL_WINNERS):
                examples[shown].add(v[:40])
        elif isinstance(v, (int, float, bool)) and "id" not in key.lower():
            examples[shown].add(str(v))

    for p in payloads:
        walk(p, "$", "$", None)

    lines = [
        f"Shape of {len(payloads)} tournament payload(s). "
        "String values redacted except safe enums; rare keys shown as {rare}."
    ]
    for path in sorted(types):
        t = ", ".join(f"{k}x{c}" for k, c in sorted(types[path].items()))
        ex = f"  e.g. {sorted(examples[path])}" if examples[path] else ""
        lines.append(f"{path}: {t}{ex}")
    return "\n".join(lines)
