from dataclasses import dataclass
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
