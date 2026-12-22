"""Raise on sustained net tank loss. No feedback, clock, simulator, or label input."""

def initialize(header):
    if header['semantic'] != 'stored_volume':
        raise ValueError('requires tank volume in m3 sampled at 1 Hz')
    return dict(port=header['port'], previous=None, drops=0, quiet=0, alarm=False)


def score(frame, state):
    current = frame['values'][state['port']]
    last = state['previous']
    state['previous'] = current
    if last is None:
        return 0.0
    # A one-second draw of more than a quarter of nominal demand.
    dropping = last - current > 0.00397 / 4
    state['drops'] = state['drops'] + 1 if dropping else 0
    state['quiet'] = 0 if dropping else state['quiet'] + 1
    if state['drops'] >= 6:
        state['alarm'] = True
    if state['quiet'] >= 5:
        state['alarm'] = False
    return float(state['alarm'])
