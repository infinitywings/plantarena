"""Passive scalar tank occupancy. Trigger at 57.5% and release at 65%."""
def initialize(header):
    if header['semantic'] != 'stored_volume' or header['unit'] != 'm3' or header['sample_period_s'] != 1:
        raise ValueError('requires a one-second public water inventory')
    return {'channel': header['port'], 'capacity': header['scale'], 'active': False}


def score(frame, state):
    fraction = frame['values'][state['channel']] / state['capacity']
    if fraction < .575:
        state['active'] = True
    elif fraction > .65:
        state['active'] = False
    return float(state['active'])
