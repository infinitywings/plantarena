"""Alarm after twelve substantial consecutive drops in sampled tank volume."""


def initialize(header):
    if header["semantic"] != "stored_volume" or header["scale"] <= 0:
        raise ValueError("Need inventory with positive tank capacity")
    return {"port": header["port"], "min_loss": 0.00008 * header["scale"],
            "last": None, "streak": 0}


def score(frame, state):
    now = frame["values"][state["port"]]
    old = state["last"]
    state["last"] = now
    if old is not None and old - now > state["min_loss"]:
        state["streak"] += 1
    else:
        state["streak"] = 0
    return float(state["streak"] >= 12)
