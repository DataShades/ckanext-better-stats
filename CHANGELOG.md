# Changelog

All notable changes to `ckanext-better-stats` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/DataShades/ckanext-better-stats/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/DataShades/ckanext-better-stats/compare/v2.0.1...v2.1.0
[2.0.0]: https://github.com/DataShades/ckanext-better-stats/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/DataShades/ckanext-better-stats/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/DataShades/ckanext-better-stats/releases/tag/v1.0.0
