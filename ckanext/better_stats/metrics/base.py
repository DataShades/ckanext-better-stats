from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from typing import Any, ClassVar
from urllib.parse import urlencode

import ckan.plugins.toolkit as tk

from ckanext.better_stats import cache, const
from ckanext.better_stats.model import MetricConfig
from ckanext.better_stats.visualization import (
    Visualization,
    VisualizationRegistry,
    viz_id,
)

# A metric may declare its supported/default visualizations as built-in enum
# members or as plain string ids registered by an extension.
VizRef = const.VisualizationType | str

# Every optional card control, the default for :attr:`MetricBase.features`.
ALL_FEATURES: frozenset[const.MetricFeature] = frozenset(const.MetricFeature)

log = logging.getLogger(__name__)


class MetricBase(ABC):
    """Base class for all metrics.

    Subclasses must implement :meth:`get_data` and should declare
    :attr:`supported_visualizations` and :attr:`default_visualization` as
    class attributes alongside any visualization methods they support.

    Visualization methods (:meth:`get_chart_data`, :meth:`get_table_data`,
    :meth:`get_card_data`) return ``None`` by default, signalling that the
    metric does not support that particular view.  Override only the ones
    listed in :attr:`supported_visualizations`.

    The :attr:`scope` class variable controls cache isolation:

    * ``MetricScope.GLOBAL`` (default) — one shared cache entry for the whole
      site.  Use this for metrics whose results are identical for every user
      (e.g. system metrics or aggregate counts that bypass SOLR and always
      reflect the full dataset catalogue).

    * ``MetricScope.USER`` — a separate cache entry per authenticated user,
      keyed by ``tk.current_user.id``.  Use this for metrics whose results
      must respect CKAN's SOLR ``permission_labels``, i.e. when the data
      shown should differ depending on which datasets the requesting user is
      allowed to see.

    The :attr:`features` class variable lists the optional card controls
    (favorite, refresh, export, embed, ...) the metric supports.  All of them
    are on by default; narrow the set to hide a control.  Features backed by
    an endpoint (export, embed/share, favorite) are refused server-side too.

    The :attr:`layout` class variable picks the dashboard container the card
    is placed in (see :class:`~ckanext.better_stats.const.MetricLayout`), and
    :attr:`variant` is a style modifier rendered as ``metric-card--<variant>``.

    A metric may offer filters (see :meth:`get_filters`): dropdowns on the card
    whose values are read back from :attr:`filter_values` and become part of
    the cache key.  It may also return a short :meth:`get_caption`, shown
    under the card title and recomputed with the data.
    """

    supported_visualizations: ClassVar[list[VizRef]] = [const.VisualizationType.CHART]
    default_visualization: ClassVar[VizRef] = const.VisualizationType.CHART
    icon: ClassVar[str] = "fa-solid fa-chart-bar"
    supported_export_formats: ClassVar[list[str]] = ["csv", "json", "xlsx", "image"]
    scope: ClassVar[const.MetricScope] = const.MetricScope.GLOBAL
    group: ClassVar[const.MetricGroup] = const.GENERAL_GROUP
    features: ClassVar[frozenset[const.MetricFeature]] = ALL_FEATURES
    layout: ClassVar[const.MetricLayout] = const.MetricLayout.GRID
    variant: ClassVar[str] = ""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Validate the visualization configuration of every metric subclass."""
        super().__init_subclass__(**kwargs)

        if not cls.supported_visualizations:
            raise ValueError(
                f"{cls.__name__}: supported_visualizations must not be empty",
            )

        # Compare by normalised id so enum members and string ids mix freely.
        # We deliberately do *not* check against the VisualizationRegistry here:
        # metric classes are defined at import time, before extensions get a
        # chance to register their custom visualization types via the signal.
        supported_ids = [viz_id(v) for v in cls.supported_visualizations]
        if viz_id(cls.default_visualization) not in supported_ids:
            raise ValueError(
                f"{cls.__name__}: default_visualization "
                f"{viz_id(cls.default_visualization)!r} is not listed in "
                f"supported_visualizations {supported_ids}",
            )

    def __init__(  # noqa: PLR0913 PLR0917
        self,
        name: str,
        title: str = "",
        description: str = "",
        col_span: int = 3,
        row_span: int = 1,
        order: int = 100,
        cache_timeout: int = 600,
        access_level: str = const.AccessLevel.PUBLIC.value,
    ) -> None:
        self.name = name
        self.title = title
        self.description = description
        self.col_span = col_span
        self.row_span = row_span
        self.order = order
        self.cache_timeout = cache_timeout
        self.access_level = access_level
        # Selected filter values, set by :meth:`apply_filters`.
        self.filter_values: dict[str, str] = {}
        self._filters: list[const.MetricFilter] | None = None

    @property
    def base_cache_key(self) -> str:
        """Return the cache key of the metric's unfiltered data (see :attr:`cache_key`)."""
        if self.scope is const.MetricScope.USER:
            user_id = tk.current_user.id or "anonymous"
            return f"better_stats:user:{user_id}:metric:{self.name}"

        return f"better_stats:global:metric:{self.name}"

    @property
    def cache_key(self) -> str:
        """Return the base cache key for this metric (without viz-type suffix).

        Global metrics share one key across all users::

            better_stats:global:metric:<name>

        User-scoped metrics are keyed by the current user's ID::

            better_stats:user:<user_id>:metric:<name>

        Filter values other than the defaults are appended, so each selection
        is cached on its own::

            better_stats:global:metric:<name>:f:<filter>=<value>&...
        """
        selected = self.selected_filters()

        if not selected:
            return self.base_cache_key

        return f"{self.base_cache_key}:f:{urlencode(sorted(selected.items()))}"

    def get_filters(self) -> list[const.MetricFilter]:
        """Return the filters shown on the metric card, ``[]`` for none.

        Called once per metric instance (a fresh one serves every request, see
        :attr:`filters`), so the options may depend on the current user
        (e.g. the organizations they belong to).
        """
        return []

    @property
    def filters(self) -> list[const.MetricFilter]:
        """Return :meth:`get_filters`, computed once per metric instance."""
        if self._filters is None:
            self._filters = self.get_filters()
        return self._filters

    def apply_filters(self, args: Mapping[str, str]) -> None:
        """Set :attr:`filter_values` from ``filter.<name>`` items of *args*.

        *args* is usually the request's query arguments.  A missing value, or
        one that is not among the filter's options, falls back to its default.
        """
        values: dict[str, str] = {}

        for metric_filter in self.filters:
            value = args.get(f"filter.{metric_filter.name}", metric_filter.default)
            values[metric_filter.name] = value if metric_filter.option(value) else metric_filter.default

        self.filter_values = values

    def selected_filters(self) -> dict[str, str]:
        """Return the filter values that differ from the filters' defaults."""
        if not self.filter_values:
            return {}

        defaults = {f.name: f.default for f in self.filters}

        return {name: value for name, value in self.filter_values.items() if value != defaults.get(name)}

    def get_filter_value(self, name: str) -> str:
        """Return the selected value of filter *name*, or its default."""
        if name in self.filter_values:
            return self.filter_values[name]

        metric_filter = next((f for f in self.filters if f.name == name), None)
        return metric_filter.default if metric_filter else ""

    @classmethod
    def has_caption(cls) -> bool:
        """Return ``True`` if the metric overrides :meth:`get_caption`."""
        return cls.get_caption is not MetricBase.get_caption

    def get_caption(self) -> str | None:
        """Return a short line shown under the card title, or ``None``.

        E.g. ``"42 of 120 datasets updated"``.  It is cached with the data
        and follows the selected filters.
        """
        return None

    def get_cached_caption(self) -> str | None:
        """Return :meth:`get_caption`, reading from cache when available."""
        if not self.has_caption():
            return None

        key = f"{self.cache_key}:caption"

        cached = cache.cache_get(key)
        if cached is not None:
            return cached

        caption = self.get_caption()
        if caption is not None:
            cache.cache_set(key, caption, self.cache_timeout)

        return caption

    @abstractmethod
    def get_data(self) -> dict[str, Any] | list[Any] | int | float:
        """Fetch raw data for the metric.

        This is the only method subclasses are required to implement.
        All visualization methods call this (directly or indirectly).
        """

    def get_chart_data(self) -> dict[str, Any] | None:
        """Return a Chart.js-compatible config dict, or ``None`` if unsupported."""
        return None

    def get_table_data(self) -> dict[str, Any] | None:
        """Return ``{"headers": [...], "rows": [[...], ...]}`` or ``None`` if unsupported."""
        return None

    def get_card_data(self) -> dict[str, Any] | None:
        """Return card data.

        Return ``{"value": ..., "label": ...}`` or ``None`` if unsupported.

        The default implementation works for any metric whose :meth:`get_data`
        returns a plain ``int`` or ``float``.
        """
        data = self.get_data()
        if isinstance(data, (int, float)):
            return {"value": data, "label": self.title}
        return None

    def get_progress_data(self) -> dict[str, Any] | None:
        """Return progress data.

        Return ``{"items": [{"label": str, "value": num, "max": num, "unit": str}]}``
        or ``None`` if unsupported.

        Each item renders as a labelled horizontal progress bar.
        """
        return None

    def get_stat_data(self) -> dict[str, Any] | None:
        """Return stat-tile data, or ``None`` if unsupported.

        Return ``{"value": ..., "caption": str, "secondary": {...}, "trend": {...}}``
        where ``caption``, ``secondary`` and ``trend`` are optional.
        ``secondary`` renders next to the main value as
        ``{"value": ..., "suffix": str, "icon": str}`` (e.g. a ``4.4 / 5``
        rating with a star icon), all keys but ``value`` optional.  ``trend``
        renders in the caption row (after ``·`` when ``caption`` is also set)
        as ``{"direction": "up" | "down" | "flat", "text": str, "icon": str}``
        where ``direction`` (defaults to ``"flat"``) and ``icon`` are optional.
        The tile's icon and title come from the metric itself.
        """
        return None

    def _compute_viz_data(self, viz_type: VizRef) -> dict[str, Any] | None:
        """Dispatch to the appropriate visualization method without caching.

        Resolution is by convention: visualization ``foo`` is served by a
        ``get_foo_data`` method on the metric.  This is what lets an extension
        add a brand-new visualization type (e.g. ``user_map`` ->
        ``get_user_map_data``) without any change to this class.  The four
        built-ins (``chart``/``table``/``card``/``progress``/``stat``) follow the same
        convention.  Returns ``None`` for unknown or unsupported types.
        """
        handler: Callable[[], dict[str, Any] | None] | None = getattr(self, f"get_{viz_id(viz_type)}_data", None)
        return handler() if callable(handler) else None

    def get_viz_data(self, viz_type: VizRef) -> dict[str, Any] | None:
        """Return visualization data for *viz_type*, reading from cache when available.

        On a cache miss the result of :meth:`_compute_viz_data` is stored
        before being returned.  Returns ``None`` for unsupported types.
        """
        key = f"{self.cache_key}:{viz_id(viz_type)}"

        cached = cache.cache_get(key)
        if cached is not None:
            return cached

        data = self._compute_viz_data(viz_type)
        if data is not None:
            cache.cache_set(key, data, self.cache_timeout)

        return data

    def supports_visualization(self, viz_type: VizRef) -> bool:
        """Return ``True`` if this metric supports *viz_type*."""
        target = viz_id(viz_type)
        return any(viz_id(v) == target for v in self.supported_visualizations)

    def get_cached_data(self, viz_type: VizRef, refresh: bool = False) -> dict[str, Any] | None:
        """Return visualization data for *viz_type*, with optional forced refresh.

        When *refresh* is ``True`` the cached entry for *viz_type* is deleted
        before fetching, guaranteeing fresh data is returned and re-cached.
        For invalidating all visualization types at once use
        :meth:`refresh_cache`.
        """
        if refresh:
            cache.cache_delete(f"{self.cache_key}:{viz_id(viz_type)}")
            if self.has_caption():
                cache.cache_delete(f"{self.cache_key}:caption")

        return self.get_viz_data(viz_type)

    def refresh_cache(self) -> None:
        """Invalidate all cached visualization entries for this metric.

        For **global** metrics one key per *supported* visualization is deleted
        directly (covering custom visualization types registered by extensions,
        not just the built-ins), along with the caption and, by pattern, every
        filtered entry.

        For **user-scoped** metrics a Redis ``SCAN`` is used to delete every
        entry matching ``better_stats:user:*:metric:<name>:*``, covering all
        users at once.  This is the correct behaviour for admin-initiated cache
        clears — it ensures no stale per-user entries linger after a forced
        refresh.
        """
        if self.scope is const.MetricScope.USER:
            cache.cache_delete_pattern(f"better_stats:user:*:metric:{self.name}:*")
            return

        base_key = self.base_cache_key

        for viz in self.supported_visualizations:
            cache.cache_delete(f"{base_key}:{viz_id(viz)}")

        if self.has_caption():
            cache.cache_delete(f"{base_key}:caption")

        if self.filters:
            cache.cache_delete_pattern(f"{base_key}:f:*")

    @property
    def default_visualization_id(self) -> str:
        """Return the id of the default visualization as a plain string."""
        return viz_id(self.default_visualization)

    def get_visualizations(self) -> list[Visualization]:
        """Return resolved :class:`Visualization` descriptors for this metric.

        Each supported visualization (enum member or string id) is resolved
        through the :class:`VisualizationRegistry` so templates and the JSON API
        have a uniform ``{name, label, icon}`` shape, with a graceful fallback
        for ids nothing registered.
        """
        return [VisualizationRegistry.resolve(v) for v in self.supported_visualizations]

    @classmethod
    def has_feature(cls, feature: const.MetricFeature | str) -> bool:
        """Return ``True`` if the metric supports the optional *feature*.

        *feature* may be a :class:`~ckanext.better_stats.const.MetricFeature`
        member or its string value (handy in templates).
        """
        try:
            return const.MetricFeature(feature) in cls.features
        except ValueError:
            return False

    @classmethod
    def can_export(cls) -> bool:
        """Return ``True`` if metric data may be exported."""
        return cls.has_feature(const.MetricFeature.EXPORT) and bool(cls.supported_export_formats)

    @classmethod
    def can_embed(cls) -> bool:
        """Return ``True`` if the metric may be served on the embed page.

        Both the embed snippet and the copied share link point at it.
        """
        return cls.has_feature(const.MetricFeature.EMBED) or cls.has_feature(const.MetricFeature.SHARE)

    def get_export_data(self) -> dict[str, Any]:
        """Return data in export format (defaults to table data)."""
        return self.get_table_data() or {}

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict of metric metadata."""
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "icon": self.icon,
            "group": {
                "name": self.group.name,
                "label": self.group.label,
                "icon": self.group.icon,
            },
            "col_span": self.col_span,
            "row_span": self.row_span,
            "order": self.order,
            "supported_visualizations": [
                {"name": v.name, "label": v.label, "icon": v.icon} for v in self.get_visualizations()
            ],
            "default_visualization": self.default_visualization_id,
            "supported_export_formats": list(self.supported_export_formats),
            "features": sorted(f.value for f in self.features),
            "layout": self.layout.value,
            "variant": self.variant,
            "access_level": self.access_level,
            "filters": [
                {
                    "name": f.name,
                    "label": f.label,
                    "default": f.default,
                    "options": [{"value": o.value, "label": o.label, "group": o.group} for o in f.options],
                }
                for f in self.filters
            ],
        }


class StatMetric(MetricBase):
    """A plain stat tile: icon, title, a big value and an optional caption.

    No card controls (favorite, refresh, export, embed, ...), a single
    ``stat`` visualization, placed in the compact strip with the ``plain``
    style.  Subclasses implement :meth:`get_data` and :meth:`get_stat_data`;
    widen :attr:`features` to bring a control back.
    """

    supported_visualizations: ClassVar[list[VizRef]] = [const.VisualizationType.STAT]
    default_visualization: ClassVar[VizRef] = const.VisualizationType.STAT
    supported_export_formats: ClassVar[list[str]] = []
    features: ClassVar[frozenset[const.MetricFeature]] = frozenset()
    layout: ClassVar[const.MetricLayout] = const.MetricLayout.STRIP
    variant: ClassVar[str] = "plain"


register_metrics_signal = tk.signals.ckanext.signal(
    "better_stats:register_metrics",
    "Register metrics for the better_stats extension",
)


class MetricRegistry:
    """Registry for all available metrics.

    Metric factories (zero-argument callables returning a :class:`MetricBase`)
    are registered via :meth:`register`.  Passing a class directly is the
    normal usage — each concrete metric class takes no constructor arguments.
    All read methods return freshly instantiated :class:`MetricBase` objects
    sorted by :attr:`~MetricBase.order`.
    """

    METRICS: ClassVar[dict[str, Callable[[], MetricBase]]] = {}
    _loaded: ClassVar[bool] = False

    @classmethod
    def _ensure_loaded(cls) -> None:
        """Fire the registration signal exactly once per process lifetime."""
        if not cls._loaded:
            log.info("Better Stats: registering metrics")
            cls._loaded = True
            register_metrics_signal.send()

    @classmethod
    def has_metric(cls, name: str) -> bool:
        """Return ``True`` if a metric is registered under *name*."""
        cls._ensure_loaded()
        return name in cls.METRICS

    @classmethod
    def register(cls, name: str, metric_factory: Callable[[], MetricBase]) -> None:
        """Register *metric_factory* under *name*.

        *metric_factory* must be a zero-argument callable that returns a
        :class:`MetricBase` instance.  Passing the metric class itself is the
        typical usage (e.g. ``MetricRegistry.register("foo", FooMetric)``).
        """
        cls.METRICS[name] = metric_factory

    @classmethod
    def get_metric(cls, name: str) -> MetricBase | None:
        """Return a configured instance of the named metric, or ``None`` if not found or disabled."""
        cls._ensure_loaded()
        factory = cls.METRICS.get(name)

        if not factory:
            return None

        metric = factory()
        cfg = MetricConfig.for_metric(name)

        if cfg is not None:
            if not cfg.enabled:
                return None

            metric.order = cfg.order
            metric.col_span = cfg.col_span
            metric.row_span = cfg.row_span
            metric.cache_timeout = cfg.cache_timeout
            if cfg.access_level is not None:
                metric.access_level = cfg.access_level

        return metric

    @classmethod
    def get_all_metrics(cls) -> list[MetricBase]:
        """Return fresh instances of all registered metrics, sorted by order."""
        cls._ensure_loaded()

        return sorted(
            (factory() for factory in cls.METRICS.values()),
            key=lambda m: m.order,
        )

    @classmethod
    def get_enabled_metrics(cls) -> list[MetricBase]:
        """Return enabled metrics sorted by stored order.

        Queries :class:`~ckanext.better_stats.model.MetricConfig` for each
        registered metric and applies stored overrides (``enabled``, ``order``,
        ``col_span``, ``row_span``, ``cache_timeout``, ``access_level``) to the metric
        instance before returning.  Metrics with ``enabled=False`` are
        excluded.
        """
        cls._ensure_loaded()

        results: list[MetricBase] = []

        for name, factory in cls.METRICS.items():
            metric = factory()
            cfg = MetricConfig.for_metric(name)

            if cfg is None:
                results.append(metric)
                continue

            if not cfg.enabled:
                continue

            metric.order = cfg.order
            metric.col_span = cfg.col_span
            metric.row_span = cfg.row_span
            metric.cache_timeout = cfg.cache_timeout
            if cfg.access_level is not None:
                metric.access_level = cfg.access_level

            results.append(metric)

        return sorted(results, key=lambda m: m.order)

    @classmethod
    def reset(cls) -> None:
        """Clear all registered metrics and reset the loaded flag.

        Intended for use in tests only.
        """
        cls.METRICS.clear()
        cls._loaded = False
