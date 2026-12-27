"""Offline controls for the bounded S1 reader. No simulator or real archive required."""
import copy
import gzip
import io
import json
import math
from pathlib import Path
import sys

import pytest

from setup import s1_motion_channel_review as review


def test_integrate_components_before_norm():
    rows = {1: ([0, 0], [0, .24]), 2: ([.001, 0], [0, 0])}
    result = review.motion(rows, 1, 2, lambda r: r)
    assert result['pose_norm'] == result['trapezoid_norm'] == 1
    assert result['trapezoid_residual_norm'] == pytest.approx(math.sqrt(2))
    assert result['right_residual_norm'] == 1


def test_scan_stride_and_sign():
    result = review.motion({1: 0, 2: -.01}, 1, 2, lambda x: ([x], [-.1]), stride=12)
    assert result['frames'] == [12, 24]
    assert result['seconds'] == [.1, .2]
    assert result['trapezoid'] == pytest.approx([-10])
    assert result['pose_delta'] == [-10]


@pytest.mark.parametrize('bad', [([], []), ([1], [1, 2]), ([math.inf], [0]), ([1], [math.nan])])
def test_rejects_invalid_coordinate(bad):
    with pytest.raises(ValueError, match='coordinate'):
        review.motion({1: bad, 2: ([0], [0])}, 1, 2, lambda r: r)


@pytest.fixture
def files(monkeypatch):
    blobs = {}
    original = gzip.open
    def open_gzip(path, mode):
        return original(io.BytesIO(gzip.compress(blobs[path])), mode)
    monkeypatch.setattr(gzip, 'open', open_gzip)
    return blobs


def test_only_decompressed_prefix_is_pinned(files):
    file = Path('fixture.gz')
    files[file] = b'a\nb\nunexamined tail\n'
    pinned = review.sha(b'a\nb\n')
    assert list(review.prefix(file, 2, pinned)) == [(1, b'a\n'), (2, b'b\n')]
    files[file] = b'a\nchanged\n'
    with pytest.raises(ValueError, match='Changed prefix'):
        list(review.prefix(file, 2, pinned))
    files[file] = b'a\nb'
    with pytest.raises(ValueError, match='Truncated'):
        list(review.prefix(file, 2, pinned))


@pytest.mark.parametrize('field', ['tick', 'sim_s', 'ordinal'])
def test_clock_and_ordinal_are_checked_even_with_matching_digest(files, monkeypatch, field):
    row = dict(tick=60, sim_s=.1)
    ordinal = 0
    if field == 'ordinal':
        ordinal = 4
    else:
        row[field] *= 2
    data = (json.dumps([ordinal, 0, [], row])+'\n').encode()
    files[Path('trace.delta.jsonl.gz')] = data
    monkeypatch.setitem(review.PREFIX, 'trace.delta', (1, review.sha(data)))
    with pytest.raises(ValueError):
        review.samples(Path('.'), 'trace.delta', [(1, 1)])


AXES = {'FineZ': dict(axis='Z', parent='CoarseZ')}


def hold():
    rows = {}
    for f in range(5, 127):
        # Equal parent and child movement. The solver's relative velocity has a bias.
        axes = {'FineZ': dict(p=[0, 0, .001*f], v=[0, 0, .112]),
                'CoarseZ': dict(p=[0, 0, .001*f], v=[0, 0, .12])}
        image = dict(body_tag='B000', lid_tag='LB000', lid_pull_N=2., fine_velocity_m_s=0.)
        rows[f] = dict(axes=axes, image=image, rate=0., solver=-.008, pull=2.)
    return rows


def test_parent_relative_and_physics_vs_plc_cadence():
    rows = hold()
    rows[7]['pull'] = 0.  # Between two PLC scans
    report = review.proof_hold(rows, 6, 126, AXES)
    assert report['physics_samples'] == 121
    assert report['pulls_inside_band'] == 120
    assert report['plc_images'] == report['encoder_inside_speed_limit_at_scans'] == 21
    assert report['plc_force_range_N'] == [2., 2.]
    assert report['solver_inside_speed_limit_at_scans'] == 0
    assert report['fine_z']['pose_delta'] == [0]
    assert report['fine_z']['trapezoid'] == pytest.approx([-8])


@pytest.mark.parametrize('key', ['body_tag', 'lid_tag', 'lid_pull_N', 'fine_velocity_m_s'])
def test_proof_image_must_match_raw_scan(key):
    rows = hold()
    rows[60]['image'][key] = None
    with pytest.raises(ValueError, match='Proof image'):
        review.proof_hold(rows, 6, 126, AXES)


@pytest.mark.parametrize('key', ['rate', 'solver'])
def test_raw_rate_drift(key):
    rows = hold()
    rows[37][key] = .5
    with pytest.raises(ValueError, match='FineZ rate'):
        review.proof_hold(rows, 6, 126, AXES)


def test_lid_unload_strict_threshold():
    lid = dict(p=[0, 0, 0], v=[.02, 0, 0])
    pair = dict(body=dict(p=[0, 0, 0], v=[0, 0, 0]), lid=lid,
                geometry=dict(relative_speed_m_s=.02))
    r = {'lid_states': {'LA000': lid}, 'pairs': {'A000:LA000': pair}}
    events = [dict(lid_id='LA000', frame=f) for f in (1, 2)]
    engagement = dict(body_id='A000', lid_id='LA000', event='physical_retention_engaged',
                      frame=3, compression_frames=1)
    docs = {'lid_events.json': {'A': events}, 'retainer_events.json': {'A': [engagement]}}
    rows = {f: copy.deepcopy(r) for f in range(1, 4)}
    assert review.cap(rows, docs)['relative_speed_mm_s']['disagreements'] == 1
    rows[3]['pairs']['A000:LA000']['geometry']['relative_speed_m_s'] = .01
    with pytest.raises(ValueError, match='Lid speed'):
        review.cap(rows, docs)


def test_keeps_archive_and_existing_report_untouched(monkeypatch):
    output = Path(__file__)
    original = output.read_bytes()
    monkeypatch.setattr(sys, 'argv', ['review', '--output', str(output)])
    with pytest.raises(ValueError, match='fresh'):
        review.main()
    assert output.read_bytes() == original
    path = review.ROOT/review.ARCHIVE/'new.json'
    monkeypatch.setattr(sys, 'argv', ['review', '--output', str(path)])
    with pytest.raises(ValueError, match='read-only'):
        review.main()
