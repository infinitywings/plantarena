"""M1e-a revision 17: serialise a row with one append-only list spliced in from cached fragments.

The driver writes ``CellControl.summary()['order_history']`` into every handling witness row and every trace row.
The history is append-only (each entry is a deep copy made when an order closes), so each entry needs to be
serialised once. ``dumps_with_list`` produces exactly the bytes of ``json.dumps(row, allow_nan=False)``:

* with default separators, ``json.dumps(list)`` is ``'[' + ', '.join(json.dumps(x) for x in list) + ']'``;
* the row is serialised with the list replaced by a sentinel string, and the sentinel's JSON form, which must occur
  exactly once, is replaced by the cached list fragment;
* anything unexpected (sentinel collision, list replaced, shrunk, or an entry swapped for another object) falls back
  to the full serialisation or rebuilds the cache.
"""
from __future__ import annotations

import json

DUMPS_KW = {'allow_nan': False}
SENTINEL = '\x00m1ea-rev17-history-splice\x00'
SENTINEL_JSON = json.dumps(SENTINEL)


class CachedListJSON:
    """Per-entry JSON fragments of one append-only list."""

    def __init__(self):
        self._list_ref = None
        self._entries: list = []      # the entry objects, held so their identity stays checkable
        self._frags: list[str] = []
        self.rebuilds = 0

    def _reset(self, lst):
        self._list_ref = lst
        self._entries = []
        self._frags = []
        self.rebuilds += 1

    def fragment(self, lst: list) -> str:
        if lst is not self._list_ref or len(lst) < len(self._entries) or any(
                lst[i] is not e for i, e in enumerate(self._entries)):
            self._reset(lst)
        for item in lst[len(self._entries):]:
            self._frags.append(json.dumps(item, **DUMPS_KW))
            self._entries.append(item)
        return '[' + ', '.join(self._frags) + ']'


class SpliceStats:
    def __init__(self):
        self.spliced = 0
        self.fallback = 0

    def summary(self):
        return {'history_splice_rows': self.spliced, 'history_splice_fallbacks': self.fallback}


def dumps_with_list(row: dict, path: tuple, cache: CachedListJSON, stats: SpliceStats | None = None) -> str:
    """``json.dumps(row, allow_nan=False)`` with ``row[path[0]]...[path[-1]]`` taken from ``cache``.

    The container at ``path[:-1]`` is modified only for the duration of the call and restored afterwards.
    """
    parent = row
    for key in path[:-1]:
        parent = parent[key]
    key = path[-1]
    lst = parent.get(key) if isinstance(parent, dict) else None
    if not isinstance(lst, list):
        if stats:
            stats.fallback += 1
        return json.dumps(row, **DUMPS_KW)
    parent[key] = SENTINEL
    try:
        text = json.dumps(row, **DUMPS_KW)
    finally:
        parent[key] = lst
    if text.count(SENTINEL_JSON) != 1:
        if stats:
            stats.fallback += 1
        return json.dumps(row, **DUMPS_KW)
    if stats:
        stats.spliced += 1
    return text.replace(SENTINEL_JSON, cache.fragment(lst), 1)
