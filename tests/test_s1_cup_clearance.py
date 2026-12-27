"""Offline geometric controls, with no Isaac Sim or real equipment."""
import math

import pytest

from setup import s1_cup_clearance as c


def test_outer_dimensions_and_actual_material():
    deck = c.assembly('parked')['cup']
    assert tuple(b-a for a,b in zip(*deck))==pytest.approx(c.CUP_SIZE)
    parts = c.shell(c.PARK_Y)
    solid = sum(math.prod(b-a for a,b in zip(*v)) for v in parts.values())
    assert math.prod(c.CUP_SIZE)-solid==pytest.approx(.088*.108*.048)
    assert c.gap(parts['floor'],c.box((3.15,c.PARK_Y,.92),(.01,.01,.01)))>0


def test_parked_cup_is_incompatible_with_original_visual_post():
    old = c.box((3.15,-1.01,.76),(.052,.052,1.52))
    assert c.gap(c.shell(c.PARK_Y)['floor'],old)<0
    assert c.gap(c.assembly('parked')['cup'],c.NEW['post'])==pytest.approx(.078)
    assert c.gap(c.assembly('swept')['cup'],c.NEW['bracket'])==pytest.approx(.034)
    assert c.gap(c.assembly('swept')['cup'],c.NEW['rail'])==pytest.approx(.027)
    assert c.gap(c.assembly('swept')['cup'],c.assembly('swept')['plate'])==pytest.approx(0.)


def test_joint_faces_match_and_clearance_is_distinct_from_mount_contact():
    for mode in ('swept','parked'):
        layout = c.assembly(mode)
        verdict = c.mount_geometry(layout)
        assert len(verdict)==21
        assert sum(v['intended'] for v in verdict.values())==6
        assert verdict['rail/plate']['nominal_mm']==pytest.approx(0.)
        assert verdict['cup/plate']['nominal_mm']==pytest.approx(0.)
        assert all(v['nominal_mm']>2 for v in verdict.values() if not v['intended'])


@pytest.mark.parametrize('lo,hi',[(3.224,3.248),(3.220,3.244),(3.195,3.247)])
def test_detached_or_penetrating_rail_is_not_a_mount(lo,hi):
    layout = c.assembly('swept')
    layout['rail'] = ((lo,-1.11,.91),(hi,-.66,.93))
    with pytest.raises(ValueError):
        c.mount_geometry(layout)


def test_lowered_head_counterexample_uses_sidewall_and_floor():
    down = c.box((3.15,-.75,.92),c.NOZZLE_SIZE)
    # At the exact indexed endpoint the tip can enter the open cavity.
    assert all(c.gap(down,b)>0 for b in c.shell(c.DOSE_Y).values())
    assert c.gap(down,c.shell(c.DOSE_Y-.054)['Y+'])<0
    assert c.gap(down,c.assembly('parked')['cup'])==pytest.approx(.21)
    assert not c.registered((3.15,-.75,.92))


@pytest.mark.parametrize('p',[(3.189,-.75,.98),(3.15,-.697,.98),(3.15,-.75,.966),
                              (3.15,-.75,1.120)])
def test_offset_or_invalid_head_fails_stress(p):
    assert not c.registered(p)


def test_raised_head_is_measured_from_lower_face():
    assert c.opening((3.15,-.75,.979651))==pytest.approx((.04,.05,.014651))
    assert c.registered((3.15,-.75,.979651))
    assert c.gap(c.box((3.15,-.865,.83),c.ROLLER_SIZE),c.assembly('swept')['cup'])==pytest.approx(.055)


def test_timing_and_100ms_edges():
    assert [c.phase(n) for n in (0,1,229,230,231)]==['swept']*4+['parked']
    row = dict(tick=60,sim_s=.1,wet=dict(time=.1,native_time_s=2931.9),
               robot=dict(frame=12),capper={k:dict(frame=12) for k in c.LANES})
    c.validate_clock(row,1)
    with pytest.raises(ValueError,match='clock'):
        c.validate_clock(row,2)
    row['capper']['B']['frame'] = 11
    with pytest.raises(ValueError,match='frame'):
        c.validate_clock(row,1)


def test_non_axis_aligned_body_rebuilt_from_pose():
    h = math.sqrt(.5)
    v = dict(body_path='/World/Bodies/B000',position_world_m=(0,0,0),
             orientation_wxyz=(h,0,0,h),aabb_min_world_m=(-.06,-.08,-.04),
             aabb_max_world_m=(.06,.08,.04))
    lo,hi = c.body_box('B000',v)
    assert lo==pytest.approx(v['aabb_min_world_m'])
    assert hi==pytest.approx(v['aabb_max_world_m'])
    with pytest.raises(ValueError,match='identity'):
        c.body_box('B001',v)
    v['aabb_max_world_m']=(.06,.08,.038)
    with pytest.raises(ValueError,match='bounds'):
        c.body_box('B000',v)


@pytest.mark.parametrize('p,q',[((float('nan'),0,0),(1,0,0,0)),((0,0,0),(0,0,0,0)),
                                ((0,0,False),(1,0,0,0)),((0,0,0),(1,0,0))])
def test_invalid_pose_refused(p,q):
    with pytest.raises(ValueError):
        c.box(p,c.BODY_SIZE,q)


def test_nearest_body_detects_raised_package_near_the_rail():
    normal = c.box((3.21,-.75,.84),c.BODY_SIZE)
    high = c.box((3.21,-.75,.869),c.BODY_SIZE)
    records = [('body_B','B000',normal),('body_B','B029',high)]
    out = c.minimums(c.assembly('parked'),records)
    assert out['rail','body_B'][0]==pytest.approx(.001)
    assert out['rail','body_B'][1]=='B029'
    assert out['rail','body_B'][0]<c.MARGIN
    assert out['cup','body_B'][0]>c.MARGIN


def test_incomplete_events_do_not_establish_dose_coverage():
    result = dict(fillers={k:dict(completed={}) for k in c.LANES})
    with pytest.raises(ValueError,match='incomplete'):
        c.windows({'A':[],'B':[]},result)


def test_pinned_local_usd_screen_if_archived():
    if not (c.ARCHIVE/'packaging.usda').exists():
        pytest.skip('local USD archive unavailable')
    pytest.importorskip('pxr.Usd')
    a,b,_ = c.scene_boxes(c.ARCHIVE/'packaging.usda',c.read(c.ARCHIVE/'mechanisms.json'))
    result = c.stage_screen(a,b)
    assert result['original']['physical_collider'] is False
    assert result['original']['parked_floor_intersection_xyz_mm']==pytest.approx([52,52,2])
    assert result['original']['first_contact_center_y_m_from_dose']==pytest.approx(-.928)
    assert result['static_minimum']['cup']['stressed_mm']==pytest.approx(93)
    assert result['local_colliders']==751
    # A solid object in the path must invalidate the variant independently.
    b['/World/WetLine/Pipework/fake'] = c.box((3.15,-.93,.90),(.012,.01,.01))
    with pytest.raises(ValueError,match='conflict'):
        c.stage_screen(a,b)
