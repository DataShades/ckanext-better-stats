from __future__ import annotations

from typing import TYPE_CHECKING

import ckan.plugins.toolkit as tk

from ckanext.better_stats import const

if TYPE_CHECKING:
    from ckanext.better_stats.metrics.base import MetricBase

BYTE_MULTIPLIER = 1024.0


def bs_get_embed_url(metric_name: str) -> str:
    """Return the absolute URL for the embed page for *metric_name*."""
    return tk.url_for("better_stats.embed_metric", metric_name=metric_name, _external=True)


def bs_get_embed_code(metric_name: str, width: str = "600", height: str = "400") -> str:
    """Return a ready-to-paste <iframe> embed snippet."""
    return (
        f'<iframe src="{bs_get_embed_url(metric_name)}" '
        f'width="{width}" height="{height}" '
        f'frameborder="0" '
        f'style="border:1px solid #e2e8f0;border-radius:8px">'
        f"</iframe>"
    )


def bs_metrics_by_layout(metrics: list[MetricBase]) -> list[tuple[str, list[MetricBase]]]:
    """Split *metrics* by layout: ``[(layout, metrics), ...]``.

    Layouts come in :class:`~ckanext.better_stats.const.MetricLayout` order
    and empty ones are left out. Metrics keep their order within a layout.
    """
    return [
        (layout.value, bucket)
        for layout in const.MetricLayout
        if (bucket := [metric for metric in metrics if metric.layout is layout])
    ]


def bs_format_bytes(num_bytes: float) -> str:
    """Convert a byte count to a human-readable string (e.g. ``"1.23 GB"``)."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < BYTE_MULTIPLIER:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= BYTE_MULTIPLIER
    return f"{num_bytes:.2f} PB"
