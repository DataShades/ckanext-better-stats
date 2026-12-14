from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from ckanext.better_stats import const, helpers


@pytest.mark.usefixtures("with_request_context")
def test_bs_get_embed_code_contains_url() -> None:
    snippet = helpers.bs_get_embed_code("dataset_count", width="800", height="600")
    assert 'width="800"' in snippet
    assert 'height="600"' in snippet
    assert "dataset_count" in snippet
    assert snippet.startswith("<iframe")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (512, "512.00 B"),
        (2048, "2.00 KB"),
        (5 * 1024**2, "5.00 MB"),
        (3 * 1024**3, "3.00 GB"),
        (1024**4, "1.00 TB"),
        (1024**5, "1.00 PB"),
    ],
)
def test_bs_format_bytes(value: float, expected: str) -> None:
    assert helpers.bs_format_bytes(value) == expected


def test_bs_metrics_by_layout() -> None:
    grid_a, grid_b = SimpleNamespace(layout=const.MetricLayout.GRID), SimpleNamespace(layout=const.MetricLayout.GRID)
    tile = SimpleNamespace(layout=const.MetricLayout.STRIP)

    result = helpers.bs_metrics_by_layout(cast(Any, [grid_a, tile, grid_b]))

    assert result == [("strip", [tile]), ("grid", [grid_a, grid_b])]


def test_bs_metrics_by_layout_skips_empty() -> None:
    grid = SimpleNamespace(layout=const.MetricLayout.GRID)

    assert helpers.bs_metrics_by_layout(cast(Any, [grid])) == [("grid", [grid])]
    assert helpers.bs_metrics_by_layout([]) == []
