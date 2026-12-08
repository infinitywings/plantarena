"""Checkout-root paths, and the mapping of paths recorded under the old checkout root (docs/scenarios/CHECKOUT_RELOCATION_20261208_EN.md).

Pinned configurations and stored outputs from before the move to D:\\CPS hold absolute paths under the old checkout,
`C:\\Users\\<user>\\OneDrive\\Desktop\\workspace\\CPS` (in WSL `/mnt/c/Users/<user>/...`). `relocate` maps such a path to
the same relative path under the current checkout, so those files keep their bytes and still resolve.
"""
import os
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

REPO_ROOT = Path(__file__).resolve().parents[1]

# The old checkout root, any user name, either separator, either case; the root must end at a separator or the string end.
_OLD_ROOT = re.compile(r'^(?P<head>/mnt/c|c:)[\\/]+users[\\/]+[^\\/]+[\\/]+onedrive[\\/]+desktop[\\/]+workspace[\\/]+cps'
                       r'(?=$|[\\/])', re.IGNORECASE)


def wsl_path(path) -> str:
    """A Windows path in its WSL form (`D:\\CPS\\x` -> `/mnt/d/CPS/x`); a POSIX path is returned as it is."""
    text = str(path)
    win = PureWindowsPath(text)
    if not win.drive or len(win.drive) != 2:
        return text
    rest = PurePosixPath(*win.parts[1:]).as_posix() if len(win.parts) > 1 else ''
    return '/mnt/' + win.drive[0].lower() + ('/' + rest if rest else '')


def relocate(path, root=None, form='auto') -> str:
    """Map a path under the old checkout root to the current checkout root; return any other path unchanged.

    form='auto': WSL form when the input was (`/mnt/c/...`) or when running on Linux, else Windows form;
    form='windows' or 'wsl' forces one (a Windows-side reader of a stored WSL path asks for 'windows').
    """
    if form not in ('auto', 'windows', 'wsl'):
        raise ValueError(f'unknown form {form!r}')
    text = str(path)
    m = _OLD_ROOT.match(text)
    if not m:
        return text
    base = str(root) if root is not None else str(REPO_ROOT)  # a string: a POSIX root must not become a Windows Path
    tail = [p for p in re.split(r'[\\/]+', text[m.end():]) if p]
    wsl_form = form == 'wsl' or (form == 'auto' and (m.group('head').lower() == '/mnt/c' or os.name != 'nt'))
    if wsl_form:
        head = (wsl_path(base) if PureWindowsPath(base).drive else base).rstrip('/')
        return '/'.join([head, *tail]) if tail else head
    return str(PureWindowsPath(base, *tail))
