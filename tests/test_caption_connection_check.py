from typing import Never, Self

import pytest

from polyglotic_desktop.connection.caption_check import (
    CAPTION_CHECK_TIMEOUT,
    captions_reach_server,
)


class Response:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_caption_connection_check_reaches_the_caption_health_path() -> None:
    asked: list[tuple[str, float]] = []

    def opened(request: object, *, timeout: float) -> Response:
        asked.append((request.full_url, timeout))  # type: ignore[attr-defined]
        return Response(200)

    assert captions_reach_server("https://captions.example.test/", open_url=opened)
    assert asked == [
        ("https://captions.example.test/health", CAPTION_CHECK_TIMEOUT.value)
    ]


@pytest.mark.parametrize("failure", [ConnectionRefusedError(), TimeoutError()])
def test_caption_connection_check_reports_refused_and_timed_out(
    failure: OSError,
) -> None:
    def opened(*_: object, **__: object) -> Never:
        raise failure

    assert not captions_reach_server("https://captions.example.test", open_url=opened)
