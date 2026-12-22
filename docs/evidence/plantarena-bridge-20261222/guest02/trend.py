"""Warn on sustained drawdown, clear when refilling is sustained."""


def initialize(header):
    if (header["semantic"], header["unit"], header["sample_period_s"]) != ("stored_volume", "m3", 1):
        raise ValueError("Expected one tank volume per second.")
    return dict(port=header["port"], previous=None, streak=0, warning=False)


def score(frame, state):
    current = frame["values"][state["port"]]
    previous = state["previous"]
    state["previous"] = current
    if previous is None:
        return 0.0
    # Require five successive changes of at least half a litre each.
    delta_litres = (current - previous) * 1000.0
    qualifying_change = delta_litres >= 0.5 if state["warning"] else delta_litres <= -0.5
    state["streak"] = state["streak"] + 1 if qualifying_change else 0
    if state["streak"] == 5:
        state["warning"] = not state["warning"]
        state["streak"] = 0
    return 1.0 if state["warning"] else 0.0
