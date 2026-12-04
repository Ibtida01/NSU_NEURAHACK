"""Mock temporal role: returns fixture signals (no logic). Real role: model/roles/temporal.py."""
from model.mock.fixture import SIGNALS, VERSION  # noqa: F401


def run(state, as_of):
    return [dict(s) for s in SIGNALS["temporal"]]
