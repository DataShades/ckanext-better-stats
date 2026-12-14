from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar
from urllib.parse import quote

import ckan.plugins.toolkit as tk
from ckan import model

from ckanext.better_stats import const
from ckanext.better_stats.metrics.base import MetricBase
from ckanext.better_stats.search import make_connection, solr_search

log = logging.getLogger(__name__)

# Value of the "All organizations" option of the organization filter.
ALL_ORGANIZATIONS = ""


def organization_filter() -> const.MetricFilter:
    """Return a filter by organization: "All organizations", then each active one by title.

    Organizations are public in CKAN, so the options are the same for every
    user. The selected value is the organization's name.
    """
    organizations = (
        model.Session.query(model.Group.name, model.Group.title)
        .filter(model.Group.is_organization.is_(True), model.Group.state == model.State.ACTIVE)
        .all()
    )

    return const.MetricFilter(
        name="organization",
        label=tk._("Organization"),
        default=ALL_ORGANIZATIONS,
        options=[
            const.FilterOption(ALL_ORGANIZATIONS, tk._("All organizations")),
            *(
                const.FilterOption(name, title or name)
                for name, title in sorted(organizations, key=lambda org: (org.title or org.name).lower())
            ),
        ],
    )


def organization_fq(metric: MetricBase) -> list[str]:
    """Return the SOLR filter queries for the metric's selected organization, ``[]`` for all."""
    name = metric.get_filter_value("organization")
    # The value is one of the filter's options, an organization name: [a-z0-9_-] only.
    return [f'organization:"{name}"'] if name else []


def count_datasets(fq: list[str]) -> int:
    """Return the number of datasets matching *fq* that the current user can see."""
    result = tk.get_action("package_search")(
        {"user": tk.current_user.name},
        {"fq": " AND ".join(fq), "rows": 0, "include_private": True},
    )
    return result["count"]


def _search_all(fq: list[str], fl: str, sort: str) -> list[dict[str, Any]]:
    """Return every dataset matching *fq* that the current user can see, page by page."""
    packages: list[dict[str, Any]] = []
    page_size = 1000
    start = 0

    while True:
        result = tk.get_action("package_search")(
            {"user": tk.current_user.name},
            {
                "fq": " AND ".join(fq),
                "fl": fl,
                "rows": page_size,
                "start": start,
                "sort": sort,
                "include_private": True,
            },
        )

        batch = result["results"]

        if not batch:
            break

        packages.extend(batch)

        if start + len(batch) >= result["count"]:
            break

        start += page_size

    return packages


class DatasetCountMetric(MetricBase):
    """Total number of active datasets in the system.

    A single numeric value — only card and table visualizations are meaningful.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CARD,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.TABLE
    icon: ClassVar[str] = "fa-solid fa-database"
    supported_export_formats = ["csv", "xlsx"]
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="dataset_count",
            title=tk._("Total Datasets"),
            description=tk._("Total number of datasets in the system"),
            order=30,
        )

    def get_data(self) -> int:
        result = tk.get_action("package_search")(
            {"user": tk.current_user.name},
            {"rows": 0, "include_private": True},
        )
        return result["count"]

    def get_table_data(self) -> dict[str, Any]:
        return {
            "headers": [tk._("Metric"), tk._("Value")],
            "rows": [[tk._("Total Datasets"), self.get_data()]],
        }


class DatasetsByOrganizationMetric(MetricBase):
    """Distribution of datasets across organisations."""

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CHART,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.CHART
    icon: ClassVar[str] = "fa-solid fa-building"
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="datasets_by_org",
            title=tk._("Datasets by Organization"),
            description=tk._("Distribution of datasets across organizations"),
            order=10,
            col_span=6,
            row_span=2,
        )

    def get_data(self) -> list[dict[str, Any]]:
        result = tk.get_action("package_search")(
            {"user": tk.current_user.name},
            {
                "rows": 0,
                "include_private": True,
                "facet.field": ["organization"],
                "facet.limit": -1,
            },
        )
        items = result.get("search_facets", {}).get("organization", {}).get("items", [])
        return sorted(
            [
                {
                    "organization": item["display_name"],
                    "count": item["count"],
                    "url": f"/organization/{item['name']}",
                }
                for item in items
            ],
            key=lambda x: x["count"],
            reverse=True,
        )

    def get_chart_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "tooltip": {"trigger": "item"},
            "legend": {"orient": "vertical", "left": "left"},
            "series": [
                {
                    "type": "pie",
                    "radius": "60%",
                    "data": [{"name": item["organization"], "value": item["count"]} for item in data],
                }
            ],
        }

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Organization"), tk._("Dataset Count")],
            "rows": [[{"text": item["organization"], "url": item["url"]}, item["count"]] for item in data],
        }


class DatasetCreationHistoryMetric(MetricBase):
    """Number of datasets created per day, in chronological order.

    The ``period`` filter narrows the history to the last 30 days, 90 days or
    12 months (today included); the default is all time. The caption totals
    the datasets created in the selected period.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CHART,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.CHART
    icon: ClassVar[str] = "fa-solid fa-calendar-days"
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    ALL_TIME: ClassVar[str] = ""
    # Filter value -> start of the period, as SOLR date math.
    PERIOD_STARTS: ClassVar[dict[str, str]] = {
        "30d": "NOW/DAY-29DAYS",
        "90d": "NOW/DAY-89DAYS",
        "12m": "NOW/DAY-1YEAR+1DAY",
    }

    def __init__(self) -> None:
        super().__init__(
            name="dataset_creation_history",
            title=tk._("Dataset Creation History"),
            description=tk._("Number of datasets created over time"),
            order=60,
            col_span=6,
        )
        # get_data() runs SOLR queries: compute it once for the chart, table and caption.
        self._data: list[dict[str, Any]] | None = None

    def get_filters(self) -> list[const.MetricFilter]:
        return [
            const.MetricFilter(
                name="period",
                label=tk._("Period"),
                default=self.ALL_TIME,
                options=[
                    const.FilterOption(self.ALL_TIME, tk._("All time")),
                    const.FilterOption("30d", tk._("Last 30 days")),
                    const.FilterOption("90d", tk._("Last 90 days")),
                    const.FilterOption("12m", tk._("Last 12 months")),
                ],
            ),
        ]

    def get_caption(self) -> str:
        total = sum(item["count"] for item in self.get_data())
        return tk.ungettext("{num} dataset created", "{num} datasets created", total).format(num=total)

    def get_data(self) -> list[dict[str, Any]]:
        if self._data is None:
            self._data = self._creation_history()
        return self._data

    def _creation_history(self) -> list[dict[str, Any]]:
        """Return the days of the selected period with datasets created, and their counts."""
        client = make_connection()
        start = self.PERIOD_STARTS.get(self.get_filter_value("period"))

        if start is None:
            oldest = solr_search(
                fq=["state:active"],
                client=client,
                rows=1,
                sort="metadata_created asc",
                fl="metadata_created",
            )
            if not oldest.docs:
                return []

            raw = oldest.docs[0]["metadata_created"]
            start = raw.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(raw, datetime) else str(raw)

        resp = solr_search(
            fq=["state:active"],
            client=client,
            rows=0,
            facet="on",
            **{
                "facet.range": "metadata_created",
                "facet.range.start": start,
                "facet.range.end": "NOW+1DAY/DAY",
                "facet.range.gap": "+1DAY",
                "facet.range.other": "none",
            },
        )

        # SOLR returns counts as a flat list: [date, count, date, count, ...]
        counts = resp.facets["facet_ranges"]["metadata_created"]["counts"]
        return [
            {
                "day": datetime.strptime(d[:10], "%Y-%m-%d").strftime("%d %B %Y"),
                "count": c,
            }
            for d, c in zip(counts[::2], counts[1::2], strict=True)
            if c > 0
        ]

    def get_chart_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": [item["day"] for item in data]},
            "yAxis": {"type": "value", "minInterval": 1},
            "series": [
                {
                    "type": "line",
                    "data": [item["count"] for item in data],
                    "smooth": True,
                }
            ],
        }

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Day"), tk._("Datasets Created")],
            "rows": [[item["day"], item["count"]] for item in data],
        }


class ResourcesByFormatMetric(MetricBase):
    """Distribution of resources across file formats.

    Each format counts the datasets with at least one resource in it. The
    ``organization`` filter narrows it to one organization's datasets, and the
    caption gives the number of formats.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CHART,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.CHART
    icon: ClassVar[str] = "fa-solid fa-file-code"
    # Search results follow the current user's dataset permissions, so each
    # user gets their own cache entry.
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="resources_by_format",
            title=tk._("Resources by Format"),
            description=tk._("Distribution of resources across file formats"),
            col_span=6,
            order=50,
        )
        self._data: list[dict[str, Any]] | None = None

    def get_filters(self) -> list[const.MetricFilter]:
        return [organization_filter()]

    def get_caption(self) -> str:
        formats = len(self.get_data())
        return tk.ungettext("{num} format", "{num} formats", formats).format(num=formats)

    def get_data(self) -> list[dict[str, Any]]:
        if self._data is None:
            self._data = self._formats()
        return self._data

    def _formats(self) -> list[dict[str, Any]]:
        result = tk.get_action("package_search")(
            {"user": tk.current_user.name},
            {
                "fq": " AND ".join(organization_fq(self)),
                "rows": 0,
                "facet.field": ["res_format"],
                "facet.limit": -1,
                "include_private": True,
            },
        )
        items = result.get("search_facets", {}).get("res_format", {}).get("items", [])

        aggregated: dict[str, int] = {}

        for item in items:
            key = item["name"]
            aggregated[key] = aggregated.get(key, 0) + item["count"]

        return [
            {
                "format": fmt,
                "count": count,
                "url": f"/dataset/?res_format={quote(fmt)}",
            }
            for fmt, count in sorted(aggregated.items(), key=lambda x: x[1], reverse=True)
        ]

    def get_chart_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "tooltip": {"trigger": "item"},
            "legend": {"orient": "vertical", "left": "left"},
            "series": [
                {
                    "type": "pie",
                    "radius": "60%",
                    "data": [{"name": item["format"], "value": item["count"]} for item in data],
                }
            ],
        }

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Format"), tk._("Resources")],
            "rows": [
                [
                    {"text": item["format"], "url": item["url"]},
                    item["count"],
                ]
                for item in data
            ],
        }


class TopTagsMetric(MetricBase):
    """Most frequently used tags across all active datasets.

    The ``organization`` filter narrows it to one organization's datasets.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CHART,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.CHART
    icon: ClassVar[str] = "fa-solid fa-tags"
    # Search results follow the current user's dataset permissions, so each
    # user gets their own cache entry.
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="top_tags",
            title=tk._("Top Tags"),
            description=tk._("Most frequently used tags across datasets"),
            order=40,
        )

    def get_filters(self) -> list[const.MetricFilter]:
        return [organization_filter()]

    def get_data(self) -> list[dict[str, Any]]:
        result = tk.get_action("package_search")(
            {"user": tk.current_user.name},
            {
                "fq": " AND ".join(organization_fq(self)),
                "rows": 0,
                "facet.field": ["tags"],
                "facet.limit": 15,
                "include_private": True,
            },
        )
        items = result.get("search_facets", {}).get("tags", {}).get("items", [])
        return [
            {"tag": item["name"], "count": item["count"], "url": f"/dataset/?tags={quote(item['name'])}"}
            for item in items
        ]

    def get_chart_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "grid": {"left": 100, "right": 20, "top": 20, "bottom": 40},
            "xAxis": {"type": "value", "minInterval": 1, "name": tk._("Datasets")},
            "yAxis": {
                "type": "category",
                "data": [item["tag"] for item in data],
                "axisLabel": {"width": 100, "overflow": "truncate", "ellipsis": "..."},
            },
            "series": [
                {
                    "type": "bar",
                    "data": [item["count"] for item in data],
                    "colorBy": "data",
                }
            ],
        }

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Tag"), tk._("Datasets")],
            "rows": [[{"text": item["tag"], "url": item["url"]}, item["count"]] for item in data],
        }


class DatasetsWithoutResourcesMetric(MetricBase):
    """Datasets that have no attached resources.

    The ``organization`` filter narrows it to one organization's datasets, and
    the caption compares the count with all of its datasets.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CARD,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.TABLE
    icon: ClassVar[str] = "fa-solid fa-file-circle-xmark"
    # Search results follow the current user's dataset permissions, so each
    # user gets their own cache entry.
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="datasets_without_resources",
            title=tk._("Datasets Without Resources"),
            description=tk._("Datasets that have no attached resources"),
            order=110,
            access_level=const.AccessLevel.AUTHENTICATED.value,
        )
        self._data: list[dict[str, Any]] | None = None

    def get_filters(self) -> list[const.MetricFilter]:
        return [organization_filter()]

    def get_caption(self) -> str:
        total = count_datasets(organization_fq(self))
        # e.g. "15 of 1200 datasets"
        return tk.ungettext("{num} of {total} dataset", "{num} of {total} datasets", total).format(
            num=len(self.get_data()), total=total
        )

    def get_data(self) -> list[dict[str, Any]]:
        if self._data is None:
            self._data = self._datasets()
        return self._data

    def _datasets(self) -> list[dict[str, Any]]:
        packages = _search_all(
            ["num_resources:0", *organization_fq(self)],
            fl="name,title,dataset_type,metadata_created",
            sort="metadata_created desc",
        )

        return [
            {
                "name": pkg["name"],
                "title": pkg["title"] or pkg["name"],
                "created": datetime.fromisoformat(pkg["metadata_created"]).strftime("%d %B %Y"),
                "url": f"/{pkg['dataset_type']}/{pkg['name']}",
            }
            for pkg in packages
        ]

    def get_card_data(self) -> dict[str, Any]:
        return {
            "value": len(self.get_data()),
            "label": tk._("Datasets Without Resources"),
        }

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Dataset"), tk._("Created")],
            "rows": [[{"text": item["title"], "url": item["url"]}, item["created"]] for item in data],
        }

    def get_export_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Dataset"), tk._("Created"), tk._("URL")],
            "rows": [[item["title"], item["created"], item["url"]] for item in data],
        }


class StaleDatasetsMetric(MetricBase):
    """Datasets that have not been updated in a while.

    The ``not_updated_in`` filter sets how long: 6 months, a year (the
    default) or 2 years. The caption compares the count with all datasets.
    """

    supported_visualizations: ClassVar[list[const.VisualizationType]] = [
        const.VisualizationType.CARD,
        const.VisualizationType.TABLE,
    ]
    default_visualization: ClassVar[const.VisualizationType] = const.VisualizationType.TABLE
    icon: ClassVar[str] = "fa-solid fa-hourglass-end"
    # Search results follow the current user's dataset permissions, so each
    # user gets their own cache entry.
    scope: ClassVar[const.MetricScope] = const.MetricScope.USER
    group: ClassVar[const.MetricGroup] = const.DATASETS_GROUP

    def __init__(self) -> None:
        super().__init__(
            name="stale_datasets",
            title=tk._("Stale Datasets"),
            description=tk._("Datasets not updated in a while"),
            order=120,
            access_level=const.AccessLevel.AUTHENTICATED.value,
        )
        self._data: list[dict[str, Any]] | None = None

    # Filter value -> how long a stale dataset has gone without updates.
    THRESHOLDS: ClassVar[dict[str, timedelta]] = {
        "6m": timedelta(days=182),
        "1y": timedelta(days=365),
        "2y": timedelta(days=730),
    }
    DEFAULT_THRESHOLD: ClassVar[str] = "1y"

    def get_filters(self) -> list[const.MetricFilter]:
        return [
            const.MetricFilter(
                name="not_updated_in",
                label=tk._("Not updated in"),
                default=self.DEFAULT_THRESHOLD,
                options=[
                    const.FilterOption("6m", tk._("6 months")),
                    const.FilterOption("1y", tk._("1 year")),
                    const.FilterOption("2y", tk._("2 years")),
                ],
            ),
        ]

    def get_caption(self) -> str:
        total = count_datasets([])
        # e.g. "42 of 1200 datasets"
        return tk.ungettext("{num} of {total} dataset", "{num} of {total} datasets", total).format(
            num=len(self.get_data()), total=total
        )

    def get_data(self) -> list[dict[str, Any]]:
        if self._data is None:
            self._data = self._datasets()
        return self._data

    def _datasets(self) -> list[dict[str, Any]]:
        threshold = self.THRESHOLDS[self.get_filter_value("not_updated_in") or self.DEFAULT_THRESHOLD]
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - threshold
        packages = _search_all(
            [f"metadata_modified:[* TO {cutoff.strftime('%Y-%m-%dT%H:%M:%SZ')}]"],
            fl="name,title,dataset_type,metadata_modified",
            sort="metadata_modified asc",
        )

        return [
            {
                "name": pkg["name"],
                "title": pkg["title"] or pkg["name"],
                "last_updated": datetime.fromisoformat(pkg["metadata_modified"]).strftime("%d %B %Y"),
                "url": f"/{pkg['dataset_type']}/{pkg['name']}",
            }
            for pkg in packages
        ]

    def get_card_data(self) -> dict[str, Any]:
        return {"value": len(self.get_data()), "label": tk._("Stale Datasets")}

    def get_table_data(self) -> dict[str, Any]:
        data = self.get_data()
        return {
            "headers": [tk._("Dataset"), tk._("Last Updated")],
            "rows": [[{"text": item["title"], "url": item["url"]}, item["last_updated"]] for item in data],
        }

    def get_export_data(self) -> dict[str, Any]:
        return self.get_table_data()
