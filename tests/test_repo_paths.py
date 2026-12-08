"""Checkout relocation (docs/scenarios/CHECKOUT_RELOCATION_20261208_EN.md): old-root paths map to the current checkout."""
import pytest

from sim.repo_paths import REPO_ROOT, relocate, wsl_path

U = 'someone'
WIN_OLD = 'C:\\Users\\' + U + '\\OneDrive\\Desktop\\workspace\\CPS'
WSL_OLD = '/mnt/c/Users/' + U + '/OneDrive/Desktop/workspace/CPS'
ROOT = 'D:\\CPS'


def test_wsl_path():
    assert wsl_path('D:\\CPS') == '/mnt/d/CPS'
    assert wsl_path('D:\\CPS\\outputs\\x.fmu') == '/mnt/d/CPS/outputs/x.fmu'
    assert wsl_path('d:/CPS/a') == '/mnt/d/CPS/a'
    assert wsl_path('/opt/x') == '/opt/x'


@pytest.mark.parametrize('old,tail', [
    (WSL_OLD + '/outputs/p/ProcessNet.fmu', ['outputs', 'p', 'ProcessNet.fmu']),
    (WSL_OLD.upper() + '//outputs/p', ['outputs', 'p']),
    (WSL_OLD, []),
])
def test_wsl_old_root_maps_to_wsl_form(old, tail):
    assert relocate(old, root=ROOT) == '/'.join(['/mnt/d/CPS', *tail])


@pytest.mark.parametrize('old', [WIN_OLD + '\\outputs\\b\\build', WIN_OLD.lower() + '/outputs/b/build',
                                 WIN_OLD.replace('\\', '/') + '/outputs\\b/build'])
def test_windows_old_root_maps_to_windows_form(old, monkeypatch):
    monkeypatch.setattr('sim.repo_paths.os.name', 'nt')
    assert relocate(old, root=ROOT) == 'D:\\CPS\\outputs\\b\\build'


def test_forced_forms():
    assert relocate(WSL_OLD + '/outputs/a.fmu', root=ROOT, form='windows') == 'D:\\CPS\\outputs\\a.fmu'
    assert relocate(WIN_OLD + '\\outputs\\a.fmu', root=ROOT, form='wsl') == '/mnt/d/CPS/outputs/a.fmu'
    with pytest.raises(ValueError):
        relocate(WIN_OLD, form='posix')


def test_linux_root():
    assert relocate(WIN_OLD + '\\outputs\\a', root='/mnt/d/CPS', form='wsl') == '/mnt/d/CPS/outputs/a'


@pytest.mark.parametrize('other', [
    'outputs/rq_hfix_20261130/dc1_audit_v1/readback.json',  # relative
    'D:\\CPS\\outputs\\a',  # already current
    '/mnt/d/CPS/outputs/a',
    'C:\\Users\\' + U + '\\OneDrive\\Desktop\\workspace\\CPS-s06p\\outputs\\a',  # shares only a prefix
    WSL_OLD + '-s06p/outputs/a',
    '/opt/cps-modelica/venv/bin/python',
    'C:\\cps-envs\\gdn\\Scripts\\python.exe',
])
def test_other_paths_unchanged(other):
    assert relocate(other, root=ROOT) == other


def test_default_root_is_checkout():
    assert (REPO_ROOT / 'sim' / 'repo_paths.py').is_file()
    assert relocate(WIN_OLD + '\\sim\\repo_paths.py', form='windows').lower().endswith('\\sim\\repo_paths.py')
