"""A test that turns faulthandler off leaves it on for the tests after it
(`tests/faulthandler_kept.py`, polyglotic-hq 1112)."""

import pytest

pytest_plugins = ("pytester",)


def test_faulthandler_is_on_again_after_a_test_turns_it_off(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(
        test_sample="""
        import faulthandler
        import io
        import tempfile

        def test_a_crash_trace_started_and_stopped():
            with tempfile.TemporaryFile("w+") as trace:
                faulthandler.enable(trace, all_threads=True)
                faulthandler.disable()  # as CrashTrace.stop does

        def test_the_next_test_still_has_a_trace():
            assert faulthandler.is_enabled()
        """
    )
    result = pytester.runpytest("-p", "tests.faulthandler_kept")
    result.assert_outcomes(passed=2)
