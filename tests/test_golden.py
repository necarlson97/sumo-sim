"""The training environment plays every golden case step for step as recorded (tests/golden.py)."""
import os

import numpy as np
import pytest

import golden

pytestmark = pytest.mark.golden

IDS = golden.golden_ids()
pinned = pytest.mark.skipif(not os.path.exists(os.path.join(golden.PIN_DIR, "driver.zip")),
                            reason="no pinned policies: tests\\golden.py --pin")


@pinned
@pytest.mark.parametrize("case_id", IDS)
def test_case_as_golden(case_id):
    why = golden.check_case(golden.load_golden(case_id))
    assert why is None, f"{case_id}: {why}  (meant? tests\\golden.py --update -k {case_id})"


@pinned
@pytest.mark.parametrize("field,patch", [
    ("observation", "observe"),
    ("reward", "reward"),
])
def test_golden_notices_a_change(monkeypatch, field, patch):
    """A change of one ulp-sized amount in one place must show (the harness isn't blind)."""
    from sumo.env import SumoEnv
    case_id = "stand.any.bottom"
    if patch == "observe":
        real = SumoEnv.observe
        monkeypatch.setattr(SumoEnv, "observe", lambda self, i: real(self, i) + np.float32(1e-6))
    else:
        real = SumoEnv.step
        def step(self, *a, **k):
            obs, r, te, tr, info = real(self, *a, **k)
            return obs, r + 1e-12, te, tr, info
        monkeypatch.setattr(SumoEnv, "step", step)
    why = golden.check_case(golden.load_golden(case_id))
    assert why is not None and field in why, why
