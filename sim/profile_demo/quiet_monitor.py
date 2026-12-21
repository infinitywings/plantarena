"""Causal always-quiet control. No access to labels or prior state."""
def initialize(header):
    return None


def score(frame,state):
    return 0.0
