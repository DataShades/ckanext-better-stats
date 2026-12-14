# Changelog

All notable changes to `ckanext-better-stats` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.3.0] - 2026-12-14

### Added

- Metric filters: dropdowns on the metric card that narrow the data, declared
  by `MetricBase.get_filters()` as `const.MetricFilter` items with
  `const.FilterOption` choices (optionally grouped under a heading). The
  selection is sent as `filter.<name>` query arguments to the data, export
  and embed endpoints, read back with `MetricBase.get_filter_value()`, and
  cached under its own key. The batch endpoint serves the defaults; filtered
  cards load on their own.
- Metric caption: `MetricBase.get_caption()` returns a short line shown under
  the card title (e.g. a total for the selected filters). It is cached with
  the data and returned as `caption` by the data and batch endpoints.
- `dataset_creation_history` metric: a `period` filter (all time, the default,
  or the last 30 days, 90 days or 12 months) and a caption with the number of
  datasets created in the period.
- `resources_by_format`, `top_tags` and `datasets_without_resources` metrics:
  an `organization` filter (all organizations by default). Resources by
  format gets a caption with the number of formats, datasets without
  resources one with "N of M datasets".
- `stale_datasets` metric: a `not_updated_in` filter (6 months, 1 year by
  default, or 2 years) and an "N of M datasets" caption.

### Fixed

- `resources_by_format`, `top_tags`, `datasets_without_resources` and
  `stale_datasets` were cached once for the whole site although their search
  results depend on the user's dataset permissions, so the first user's
  results (private datasets included) were served to everyone. They are now
  cached per user (`MetricScope.USER`).

### Changed

- The bundled ECharts (6.0.0) is now built from
  `assets/vendor-src/echarts.js` with `npm run echarts-build`, and adds the
  radar chart. The previous online-builder bundle had no radar series, so a
  radar chart rendered as an empty card.

## [2.1.0] - 2026-12-14

### Added

- Optional card controls: a metric lists the ones it supports in the
  `features` class attribute (`const.MetricFeature`: `FAVORITE`, `REFRESH`,
  `SHARE`, `EXPORT`, `EMBED`, `VIZ_SWITCHER`, `ACCESS_BADGE`, `CACHE_AGE`,
  `EXPAND`), all of them by default. A disabled control is hidden from the
  card, and refused by the server where it has an endpoint: export returns
  `403`, the embed page `404` (unless `EMBED` or `SHARE` is on), and adding a
  favorite `400`. `MetricBase.has_feature()` and `MetricBase.can_embed()` check
  them.
- `stat` visualization (`VisualizationType.STAT`): a big value with an
  optional caption and an optional secondary value (e.g. a `★ 4.4 / 5`
  rating), served by `get_stat_data()`.
- `StatMetric` base class: a plain stat tile with no controls, placed in the
  compact strip.
- `layout` (`const.MetricLayout`: `STRIP`, `GRID`) and `variant` class
  attributes on metrics. Each group renders one `stats-<layout>` container per
  layout in use; the new strip lays tiles out in content-height rows. `variant`
  is rendered as the `metric-card--<variant>` class.
- `bs_metrics_by_layout` template helper.
- `features`, `layout` and `variant` in `MetricBase.to_dict()`.

### Changed

- `MetricBase.can_export()` is `False` when the metric has no `EXPORT` feature
  or no export formats.
- Favorites leave out metrics without the `FAVORITE` feature, so an existing
  favorite cannot get stuck without a star to remove it.
- The settings page shows the column and row spans only for `GRID` metrics.

## [2.0.0] - 2026-09-09

### Removed

- **BREAKING:** the `better_stats:before_metric_render` signal
  (`before_metric_render_signal`). Consuming a return value from a fan-out
  signal made the outcome depend on receiver order and silently let one
  subscriber shadow the others. To customise a built-in metric, subclass it and
  re-register it under the same name via `better_stats:register_metrics` — see
  [Overriding a built-in metric](https://datashades.github.io/ckanext-better-stats/signals/register_metrics/#overriding-a-built-in-metric).

### Added

- Documentation for registering custom visualization types
  (`better_stats:register_visualizations`), with `better_stats_demo` as the
  reference implementation.
- Documentation for overriding a built-in metric by subclassing and
  re-registering.

### Fixed

- `solr_search` now scopes every query to the current site's `site_id`, like
  all CKAN core searches. Previously `DatasetCreationHistoryMetric` could count
  datasets belonging to another CKAN instance sharing the same SOLR core.

## [1.1.0] - 2026-08-31

Released as git tag `v1.1.0`.

## [1.0.0] - 2026-08-07

Released as git tag `v1.0.0`.

---

Earlier releases (`v0.3.0`–`v0.9.1`) are recorded as git tags only.

[Unreleased]: https://github.com/DataShades/ckanext-better-stats/compare/v2.3.0...HEAD
[2.3.0]: https://github.com/DataShades/ckanext-better-stats/compare/v2.2.1...v2.3.0
[2.1.0]: https://github.com/DataShades/ckanext-better-stats/compare/v2.0.1...v2.1.0
[2.0.0]: https://github.com/DataShades/ckanext-better-stats/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/DataShades/ckanext-better-stats/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/DataShades/ckanext-better-stats/releases/tag/v1.0.0
