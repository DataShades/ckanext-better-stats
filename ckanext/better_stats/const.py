from dataclasses import dataclass, field
from enum import Enum

import ckan.plugins.toolkit as tk


class AccessLevel(Enum):
    PUBLIC = "public"
    AUTHENTICATED = "authenticated"
    ADMIN = "admin"


class MetricScope(Enum):
    GLOBAL = "global"
    USER = "user"


class VisualizationType(Enum):
    CHART = "chart"
    TABLE = "table"
    CARD = "card"
    PROGRESS = "progress"
    STAT = "stat"


class MetricFeature(Enum):
    """Optional controls a metric card may show.

    A metric declares the ones it supports via ``MetricBase.features``. A
    disabled feature is hidden from the card and, where it has an endpoint
    (export, embed, favorite), refused by the server too.
    """

    FAVORITE = "favorite"
    REFRESH = "refresh"
    SHARE = "share"
    EXPORT = "export"
    EMBED = "embed"
    VIZ_SWITCHER = "viz_switcher"
    ACCESS_BADGE = "access_badge"
    CACHE_AGE = "cache_age"
    EXPAND = "expand"


class MetricLayout(Enum):
    """Where a metric card is placed within its group, in this order.

    Each layout is its own container on the dashboard, ``stats-<value>``:

    * ``STRIP`` — compact row of tiles sized to their content; ``col_span``
      and ``row_span`` do not apply.
    * ``GRID`` — the regular 6-column grid with fixed-height rows.
    """

    STRIP = "strip"
    GRID = "grid"


class ExportFormat(Enum):
    CSV = "csv"
    JSON = "json"
    XLSX = "xlsx"
    IMAGE = "image"


@dataclass(frozen=True)
class FilterOption:
    """One choice of a :class:`MetricFilter`.

    ``group`` is an optional heading: consecutive options sharing it are
    listed under it in the dropdown (e.g. quarters under their year).
    """

    value: str
    label: str
    group: str = ""


@dataclass(frozen=True)
class MetricFilter:
    """A dropdown on the metric card that narrows the data the metric shows.

    The selected value reaches the metric as the ``filter.<name>`` query
    argument and is read back from :attr:`MetricBase.filter_values`. A value
    that is not among ``options`` falls back to ``default``.
    """

    name: str
    label: str
    options: list[FilterOption] = field(default_factory=list)
    default: str = ""

    def option(self, value: str) -> FilterOption | None:
        """Return the option with *value*, or ``None``."""
        return next((option for option in self.options if option.value == value), None)

    def grouped_options(self) -> list[tuple[str, list[FilterOption]]]:
        """Return the options as ``[(group, [option, ...]), ...]``, keeping their order.

        Consecutive options with the same ``group`` form one bucket; ungrouped
        options get an empty heading.
        """
        buckets: list[tuple[str, list[FilterOption]]] = []

        for option in self.options:
            if buckets and buckets[-1][0] == option.group:
                buckets[-1][1].append(option)
            else:
                buckets.append((option.group, [option]))

        return buckets


@dataclass
class MetricGroup:
    name: str
    label: str
    icon: str = ""
    description: str = ""


DATASETS_GROUP = MetricGroup(name="datasets", label=tk._("Datasets"), icon="fa-solid fa-file-alt")
ORGANIZATIONS_GROUP = MetricGroup(name="organizations", label=tk._("Organizations"), icon="fa-solid fa-building-user")
OVERVIEW_GROUP = MetricGroup(name="overview", label=tk._("Overview"), icon="fa-solid fa-bolt-lightning")
GENERAL_GROUP = MetricGroup(name="general", label=tk._("General"), icon="fa-solid fa-chart-bar")
FAVORITES_GROUP = MetricGroup(name="favorites", label=tk._("Favorites"), icon="fa fa-star")
