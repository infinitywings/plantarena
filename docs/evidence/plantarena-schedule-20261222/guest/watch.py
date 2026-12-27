"""Flag continuous occupancy for ten or more 1 Hz samples."""


def initialize(header):
    if header["semantic"] != "inspection_fixture_occupancy":
        raise ValueError("Expected an inspection fixture")
    if header["sample_period_s"] != 1:
        raise ValueError("Expected one occupancy sample per second")
    return {"port": header["port"], "run": 0}


def score(frame, state):
    occupied = frame["values"][state["port"]] > 0
    state["run"] = state["run"] + 1 if occupied else 0
    return 1.0 if state["run"] >= 10 else 0.0
