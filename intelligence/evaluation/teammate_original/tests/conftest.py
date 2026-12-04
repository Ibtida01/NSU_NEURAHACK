import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.disable(logging.CRITICAL)

from nrw_engine import Engine  # noqa: E402


@pytest.fixture
def eng():
    e = Engine()
    e.load_baseline()
    return e


def item(result, dma):
    return next(i for i in result["queue"] if i["dma_id"] == dma)
