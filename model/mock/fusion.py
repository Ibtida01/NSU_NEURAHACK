"""Mock fusion: returns the fixture queue (no logic). Real fusion: model/fusion.py."""
import copy

from model.mock.fixture import QUEUE, VERSION  # noqa: F401


def fuse(signals, state, as_of):
    return copy.deepcopy(QUEUE)
