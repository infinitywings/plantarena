"""Copy this file, implement initialize() and score(), then pass its path to --detector."""
def initialize(header):
    return {'port':header['port'],'scale':header['scale'],'first':None}

def score(frame,state):
    value=frame['values'][state['port']]
    if state['first'] is None:
        state['first']=value
    return abs(value-state['first'])/state['scale']
