# Metrics Overview

In `ckanext-better-stats`, a Metric represents an encapsulated component responsible for tracking a specific aspect of data within the CKAN ecosystem. Each Metric is tightly integrated into the framework and exposes a standardized interface for both developers and end users.

![custom metric example](./../image/custom_metric.png)

Every metric in the framework automatically benefits from multiple built-in features:

### Expandable Modal

Click `Expand` to open a metric in a separate modal window.

![custom metric example](./../image/expand_example.png)

### Export Dropdown

Click `Export` to open a dropdown menu with a variety of export options.

![custom metric example](./../image/export_example.png)

### Embedding

Each metric could be embedded in a standalone page, allowing users to view the data in a more accessible format.

You can copy the embed code from the modal and paste it into your own page.

![custom metric example](./../image/embed_example.png)

### Visualization Types

Metrics are rendered in a variety of formats, including `CHART`, `TABLE`, `CARD`, `PROGRESS`, and `STAT`. Each visualization type is declared by the metric class along with a default visualization. The framework automatically renders the appropriate visualization for each metric.

Extensions can also register brand-new visualization types (maps, word clouds, and so on) — see [Register Visualizations](./../signals/register_visualizations.md).

### Card Controls

The card controls above are all optional. A metric lists the ones it supports in its `features` class attribute (all of them by default); leave one out to hide it. Controls backed by an endpoint are refused by the server too: export returns `403`, the embed page `404` (it stays available while either `EMBED` or `SHARE` is on), and favoriting `400`.

| `MetricFeature` | Control |
|---|---|
| `FAVORITE` | Favorite star |
| `REFRESH` | Per-card refresh button |
| `SHARE` | Copy-link button |
| `EXPORT` | Export items in the actions dropdown |
| `EMBED` | Embed item in the actions dropdown |
| `VIZ_SWITCHER` | Visualization pills |
| `ACCESS_BADGE` | Access-level badge in the footer |
| `CACHE_AGE` | "Updated …" text in the footer |
| `EXPAND` | Expand button in the footer |

```python
class MyMetric(MetricBase):
    features = ALL_FEATURES - {const.MetricFeature.EMBED, const.MetricFeature.SHARE}
```

### Stat Tiles

`StatMetric` is a plain tile: the metric's icon and title, a big value and an optional caption, with no controls at all. Implement `get_data()` and `get_stat_data()`:

```python
from ckanext.better_stats.metrics.base import StatMetric

class OpenDatasetsMetric(StatMetric):
    icon = "fa-solid fa-bookmark"

    def __init__(self) -> None:
        super().__init__(name="open_datasets", title=tk._("Open datasets"))

    def get_data(self) -> int:
        return 12

    def get_stat_data(self) -> dict:
        return {
            "value": self.get_data(),
            "caption": tk._("across 4 organizations"),
            # optional, rendered next to the value, e.g. a rating
            # "secondary": {"value": 4.4, "suffix": "/ 5", "icon": "fa-solid fa-star"},
            # optional, rendered in the caption row (direction: "up" | "down" | "flat")
            # "trend": {"direction": "up", "text": "+ 12% last month", "icon": "fa-solid fa-arrow-trend-up"},
        }
```

To bring a control back, widen `features`, e.g. `features = frozenset({const.MetricFeature.REFRESH})`.

### Filters and Caption

A metric can narrow its data with dropdowns on the card. Return them from `get_filters()` (options may depend on the current user, the list is built once per request) and read the selection back with `get_filter_value()`:

```python
from ckanext.better_stats import const

class UpdatedDatasetsMetric(MetricBase):
    def get_filters(self) -> list[const.MetricFilter]:
        return [
            const.MetricFilter(
                name="period",
                label=tk._("Filter by"),
                default="",
                options=[
                    const.FilterOption("", tk._("All time")),
                    # options sharing a group are listed under its heading
                    const.FilterOption("2026-q1", tk._("Q1"), group="2026"),
                    const.FilterOption("2026-q2", tk._("Q2"), group="2026"),
                ],
            ),
        ]

    def get_data(self) -> dict:
        period = self.get_filter_value("period")  # "" for "All time"
        ...

    def get_caption(self) -> str:
        # a short line under the title, cached with the data
        return tk._("42 of 120 datasets updated")
```

The selection is sent as `filter.<name>=<value>` query arguments to the data, export and embed endpoints (so exports, copied links, embeds and the expanded view all follow it). A value that is not among the options falls back to the default. Every selection other than the defaults is cached under its own key, `<cache key>:f:<name>=<value>`. The batch request that loads the dashboard serves the defaults, and a card that is filtered to something else is loaded on its own.

`get_caption()` returns a short line shown next to the filters, e.g. a total for the selection; the API returns it as `caption`.

Built-in examples are in the [dataset metrics](dataset.md): Dataset Creation History (a `period` filter), Stale Datasets (`not_updated_in`), and Resources by Format, Top Tags and Datasets Without Resources (an `organization` filter built by `dataset_metrics.organization_filter()`).

### Layout and Variant

Two class attributes control how a card is placed and styled, and the templates render them as they are:

- `layout` (`const.MetricLayout`) picks the container the card goes into, `stats-<layout>`. Each group renders its layouts in enum order:
    - `STRIP`: a compact row above the grid, as many tiles per row as fit at 220px or wider, stretched to fill the row, each as tall as its content. `col_span` and `row_span` do not apply, so the settings page shows "Auto" instead.
    - `GRID` (default): the regular 6-column grid with fixed-height rows.
- `variant` (`str`, default empty) is a style modifier rendered as the `metric-card--<variant>` class.

`StatMetric` uses `layout = MetricLayout.STRIP` and `variant = "plain"`. A new kind of card needs a new layout value and/or a variant with its CSS, and no template changes.

### Caching

Metrics are cached with Redis, with a configurable TTL (time-to-live) value. You can refresh the cache at any time by clicking `Refresh` on a metric card or `Refresh All` in the dashboard toolbar.

### Access Control

Each metric is assigned an access level, which determines whether users can view the metric. While the dashboard is accessible to all users, not all metrics are visible to anonymous users. There are 3 access levels: `PUBLIC`, `AUTHENTICATED`, and `ADMIN`.
