from scripts.create_judge_validation_sample import _flow_quotas, select_validation_examples


def _example(flow: str, scenario: str, index: int) -> dict:
    return {"example_id": f"{flow}-{scenario}-{index}", "flow": flow, "scenario_id": scenario}


def test_flow_quotas_use_largest_remainder_allocation():
    examples = [
        *[_example("a", "a1", i) for i in range(5)],
        *[_example("b", "b1", i) for i in range(3)],
        *[_example("c", "c1", i) for i in range(2)],
    ]

    assert _flow_quotas(examples, 6) == {"a": 3, "b": 2, "c": 1}


def test_validation_selection_is_stable_unique_and_covers_scenarios():
    examples = [
        *[_example("a", "a1", i) for i in range(3)],
        *[_example("a", "a2", i) for i in range(3)],
        *[_example("b", "b1", i) for i in range(3)],
        *[_example("b", "b2", i) for i in range(3)],
    ]

    first, quotas = select_validation_examples(examples, 8, seed=7)
    second, _ = select_validation_examples(examples, 8, seed=7)

    assert [item["example_id"] for item in first] == [item["example_id"] for item in second]
    assert len({item["example_id"] for item in first}) == 8
    assert quotas == {"a": 4, "b": 4}
    assert {item["scenario_id"] for item in first} == {"a1", "a2", "b1", "b2"}
