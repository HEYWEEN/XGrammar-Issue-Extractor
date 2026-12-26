import pytest
from verify_system import MODES, cold_summary, replay_summary


def test_mask_summary_counts_only_compiled_slots_and_checks_measurements():
    mode = {
        "measurements_ns": [1000, 3000],
        "runtime_checks": 2,
        "mean_us": 2,
        "median_us": 2,
        "p95_us": 3,
        "p99_us": 3,
        "max_us": 3,
        "mean_runtime_checks": 1,
        "compile_ms": 10,
        "cache_payload_bytes": 16,
        "node_build_ns": [None, 1234],
        "eligible_nodes": 2,
    }
    report = {
        "prefixes_per_repeat": 2,
        "timed_repeats": 1,
        "records": 1,
        "first_visits": {1: [0, 0]},
        "scan_mask_and_state_sha256": "abc",
        "modes": {name: mode.copy() for name in MODES},
    }
    reference = {"prefixes": 2, "scan_mask_and_state_sha256": "abc"}
    summary = replay_summary(report, reference)
    assert summary["modes"]["adaptive_lazy"]["nodes_built"] == 1
    report["modes"]["adaptive"]["p95_us"] = 2
    with pytest.raises(ValueError, match="summary mismatch"):
        replay_summary(report, reference)
    del report["modes"]["adaptive_lazy"]
    with pytest.raises(ValueError, match="four cache"):
        replay_summary(report, reference)


def test_first_result_and_full_batch_have_different_denominators():
    runs = [
        {
            "policy": name,
            "records": len(times),
            "elapsed_ns": times,
            "first_token_ns": 100,
        }
        for name in ("eager", "lazy")
        for times in ([1000, 3000], [2000])
    ]
    result = cold_summary({"runs": runs, "traces": [{}, {}]})
    assert result["lazy"]["median_first_s"] == 1500 / 1e9
    assert result["lazy"]["batch_seconds"] == [3000 / 1e9]
