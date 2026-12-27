"""Causal development example for water drawdown and excessive fixture occupancy."""
from collections import deque


def initialize(header):
    return dict(key=header['port'], scale=header['scale'], kind=header['semantic'],
                recent=deque(maxlen=31), dwell=0)


def score(frame, state):
    v=frame['values'][state['key']]
    if state['kind']=='inspection_fixture_occupancy':
        state['dwell']=state['dwell']+1 if v>0 else 0
        return float(state['dwell']>=10)
    if state['kind']!='stored_volume':
        raise ValueError('Different observation required')
    window=state['recent']
    window.append(v)
    return float(len(window)==31 and (window[0]-v)>.005*state['scale'])
