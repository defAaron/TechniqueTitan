import numpy as np
import pytest

from technique_titan.eval.wrist_reference import reference_wrist_metrics


@pytest.mark.parametrize("mirror", [1, -1])
def test_calibrated_wrist_metrics_follow_keyboard_and_anatomical_side(mirror):
    hand = np.zeros((21, 3))
    hand[[5, 9, 13, 17]] = [[0, 1, .2], [.5, 1, .2], [.7, 1, .2], [1, 1, .2]]
    hand[:, 0] *= mirror
    elbow, up = np.array([0., -1., 0.]), np.array([0., 0., 1.])
    rotate = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]])
    result = reference_wrist_metrics(hand @ rotate, up @ rotate, elbow @ rotate)
    assert result["wrist_height_delta"] == pytest.approx(.2)
    assert result["wrist_lateral_deviation_deg"] == pytest.approx(np.degrees(np.arctan(.5)))
    assert reference_wrist_metrics(hand, up, None)["wrist_lateral_deviation_deg"] is None
    assert all(v is None for v in reference_wrist_metrics(hand, None, elbow).values())
