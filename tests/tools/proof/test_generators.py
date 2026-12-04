from tools.proof.generators import exercise, inputs, self_check


def test_generated_inputs_use_app_shapes_and_harness_sides() -> None:
    cases = list(inputs(100))
    assert {kind for kind, _seed, _value in cases} == {
        "caption_stream",
        "settings",
        "learning_events",
    }
    for kind, _seed, value in cases:
        assert exercise(kind, value)
    self_check(100)
