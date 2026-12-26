from step_errors import STEPS, decompose


def test_partition_takes_union_and_prioritizes_overlapping_relevant_blocks():
    prediction = {
        "errors": [{"code": "unknown_segment_id"}] * 2,
        STEPS: [{"start": 0, "end": 3}, {"start": 2, "end": 6}, {"start": 4, "end": 6}],
    }
    target = {"id": 4, STEPS: [(3, 5), (4, 5), (7, 9)]}
    assert decompose(prediction, target) == {
        "id": 4,
        "errors": ["unknown_segment_id"],
        "matched": 2,
        "inside_block": 2,
        "unrelated_block": 2,
        "missed": 2,
    }
