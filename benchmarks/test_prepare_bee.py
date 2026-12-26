import pytest
from prepare_bee import unseen_records


def test_previous_and_duplicate_text_are_excluded_before_sampling():
    previous = {"id": "old", "body": "Example\n report"}
    shared = " ".join(f"word{n}" for n in range(30))
    retained = {"id": "new", "body": shared}
    records = [
        (previous, {}),
        ({"id": "copy", "body": "EXAMPLE report"}, {}),
        (retained, {"steps": [1, 2]}),
        ({"id": "near", "body": shared + " ending"}, {}),
    ]
    assert unseen_records(records, [previous]) == [records[2]]


def test_wrong_previous_archive_cannot_silently_contaminate_holdout():
    with pytest.raises(ValueError, match="mismatched"):
        unseen_records([({"id": "1", "body": "different"}, {})], [{"id": "1", "body": "old"}])
