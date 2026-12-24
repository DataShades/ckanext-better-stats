from __future__ import annotations

import csv
import io
import json
import re
from typing import Any
from unittest import mock

import pytest
from openpyxl import load_workbook

from ckanext.better_stats import const
from ckanext.better_stats.metrics.base import MetricBase, MetricRegistry, StatMetric
from ckanext.better_stats.model import MetricConfig, UserFavorite
from ckanext.better_stats.views.dashboard import MetricExporter


class PublicMetric(MetricBase):
    supported_visualizations = [const.VisualizationType.TABLE]
    default_visualization = const.VisualizationType.TABLE

    def __init__(self) -> None:
        super().__init__(name="public_metric", title="Public", access_level="public")

    def get_data(self) -> int:
        return 5

    def get_table_data(self) -> dict[str, Any]:
        return {"headers": ["A", "B"], "rows": [["x", 1], ["y", 2]]}


class AdminMetric(MetricBase):
    supported_visualizations = [const.VisualizationType.CARD]
    default_visualization = const.VisualizationType.CARD

    def __init__(self) -> None:
        super().__init__(name="admin_metric", title="Admin", access_level="admin")

    def get_data(self) -> int:
        return 10


class PlainStatMetric(StatMetric):
    def __init__(self) -> None:
        super().__init__(name="plain_metric", title="Open datasets", access_level="public")

    def get_data(self) -> int:
        return 12

    def get_stat_data(self) -> dict[str, Any]:
        return {"value": self.get_data(), "caption": "across 4 organizations"}


class FilteredMetric(MetricBase):
    """Table metric whose rows and caption follow a reporting-period filter."""

    supported_visualizations = [const.VisualizationType.TABLE]
    default_visualization = const.VisualizationType.TABLE
    supported_export_formats = ["csv"]

    def __init__(self) -> None:
        super().__init__(name="filtered_metric", title="Filtered", access_level="public")

    def get_filters(self) -> list[const.MetricFilter]:
        return [
            const.MetricFilter(
                name="period",
                label="Filter by",
                options=[
                    const.FilterOption("", "All time"),
                    const.FilterOption("2026-q1", "Q1", group="2026"),
                ],
            ),
        ]

    def get_data(self) -> dict[str, Any]:
        return {"period": self.get_filter_value("period") or "all"}

    def get_caption(self) -> str:
        return f"showing {self.get_data()['period']}"

    def get_table_data(self) -> dict[str, Any]:
        return {"headers": ["Period"], "rows": [[self.get_data()["period"]]]}


@pytest.fixture
def filtered_metric_only(fresh_registry: Any) -> Any:
    MetricRegistry._loaded = True
    MetricRegistry.register("filtered_metric", FilteredMetric)


@pytest.fixture
def plain_metric_only(fresh_registry: Any) -> Any:
    MetricRegistry._loaded = True
    MetricRegistry.register("plain_metric", PlainStatMetric)
    return


@pytest.fixture
def public_metric_only(fresh_registry: Any) -> Any:
    MetricRegistry._loaded = True
    MetricRegistry.register("public_metric", PublicMetric)
    return


@pytest.fixture
def admin_metric_only(fresh_registry: Any) -> Any:
    MetricRegistry._loaded = True
    MetricRegistry.register("admin_metric", AdminMetric)
    return


@pytest.mark.usefixtures("with_plugins")
class TestMetricExporter:
    def _metric(self) -> PublicMetric:
        return PublicMetric()

    def test_csv_export(self, app: Any) -> None:
        with app.flask_app.test_request_context("/x"):
            response = MetricExporter(self._metric(), "out", const.ExportFormat.CSV.value).export_metric()
        assert response.headers["Content-Type"] == "text/csv"
        assert "out.csv" in response.headers["Content-Disposition"]

        rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
        assert rows[0] == ["A", "B"]
        assert rows[1] == ["x", "1"]

    def test_json_export(self, app: Any) -> None:
        with app.flask_app.test_request_context("/x"):
            response = MetricExporter(self._metric(), "out", const.ExportFormat.JSON.value).export_metric()
        assert response.headers["Content-Type"] == "application/json"
        envelope = json.loads(response.get_data(as_text=True))
        assert envelope["metric"] == "public_metric"
        assert envelope["title"] == "Public"
        assert envelope["data"]["headers"] == ["A", "B"]

    def test_xlsx_export(self, app: Any) -> None:
        with app.flask_app.test_request_context("/x"):
            response = MetricExporter(self._metric(), "out", const.ExportFormat.XLSX.value).export_metric()
        assert response.headers["Content-Type"].startswith("application/vnd.openxmlformats-officedocument")
        wb = load_workbook(io.BytesIO(response.get_data()))
        ws = wb.active
        assert ws is not None
        assert [c.value for c in ws[1]] == ["A", "B"]
        assert ws.cell(row=2, column=1).value == "x"

    def test_xlsx_export_handles_dict_cells(self, app: Any) -> None:
        class TableWithLinks(PublicMetric):
            def get_table_data(self) -> dict[str, Any]:
                return {
                    "headers": ["Col"],
                    "rows": [[{"text": "Hello", "url": "/x"}]],
                }

        with app.flask_app.test_request_context("/x"):
            response = MetricExporter(TableWithLinks(), "out", const.ExportFormat.XLSX.value).export_metric()
        wb = load_workbook(io.BytesIO(response.get_data()))
        ws = wb.active
        assert ws is not None
        assert ws.cell(row=2, column=1).value == "Hello"

    def test_unsupported_format_returns_400(self, app: Any) -> None:
        with app.flask_app.test_request_context("/x"):
            response = MetricExporter(self._metric(), "out", "pdf").export_metric()
        assert response.status_code == 400


@pytest.mark.usefixtures("with_plugins", "clean_db")
class TestDashboardEndpoints:
    def test_dashboard_renders(self, app: Any) -> None:
        response = app.get("/better_stats/dashboard")
        assert response.status_code == 200

    def test_dashboard_preselects_group_from_url(self, app: Any, public_metric_only: Any) -> None:
        body = app.get("/better_stats/dashboard", query_string={"group": "general"}).body

        assert 'active" data-group="general"' in body
        assert 'active" data-group="all"' not in body
        assert 'id="bstats-section-favorites" style="display: none"' in body

    def test_dashboard_unknown_group_falls_back_to_all(self, app: Any, public_metric_only: Any) -> None:
        body = app.get("/better_stats/dashboard", query_string={"group": "nope"}).body

        assert 'active" data-group="all"' in body
        assert 'id="bstats-section-favorites" style="display: none"' not in body

    def test_get_metric_data_unknown(self, app: Any) -> None:
        response = app.get("/better_stats/metric/missing")
        assert response.status_code == 404

    def test_get_metric_data_success(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/public_metric")
        assert response.status_code == 200
        body = json.loads(response.body)
        assert body["name"] == "public_metric"
        assert body["data"]["headers"] == ["A", "B"]

    def test_get_metric_data_invalid_viz_falls_back(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/public_metric?type=bogus")
        body = json.loads(response.body)
        assert body["type"] == const.VisualizationType.TABLE.value

    def test_get_metric_data_unsupported_viz_falls_back(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/public_metric?type=chart")
        body = json.loads(response.body)
        assert body["type"] == const.VisualizationType.TABLE.value

    def test_get_metric_data_refresh(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/public_metric?refresh=true")
        assert response.status_code == 200

    def test_get_metrics_batch_requires_names(self, app: Any) -> None:
        response = app.get("/better_stats/metrics", status=400)
        assert response.status_code == 400

    def test_get_metrics_batch_returns_results_and_errors(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/metrics?names=public_metric,missing")
        body = json.loads(response.body)
        assert "public_metric" in body["metrics"]
        assert "missing" in body["errors"]

    def test_export_metric_unknown(self, app: Any) -> None:
        response = app.get("/better_stats/export/missing", status=404)
        assert response.status_code == 404

    def test_export_metric_unsupported_format(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/export/public_metric?format=pdf", status=400)
        assert response.status_code == 400

    def test_export_metric_csv(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/export/public_metric?format=csv")
        assert response.status_code == 200
        assert response.headers["Content-Type"] == "text/csv"

    def test_export_metric_json(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/export/public_metric?format=json")
        assert response.status_code == 200
        assert response.headers["Content-Type"] == "application/json"

    def test_export_metric_inaccessible(self, app: Any, admin_metric_only: Any) -> None:
        response = app.get("/better_stats/export/admin_metric", status=403)
        assert response.status_code == 403

    def test_embed_metric_unknown_returns_404(self, app: Any) -> None:
        response = app.get("/better_stats/embed/missing", status=404)
        assert response.status_code == 404

    def test_embed_metric_renders(self, app: Any, public_metric_only: Any) -> None:
        response = app.get("/better_stats/embed/public_metric")
        assert response.status_code == 200
        assert response.headers["Content-Security-Policy"] == "frame-ancestors *"

    def test_toggle_favorite_anonymous(self, app: Any, public_metric_only: Any) -> None:
        response = app.post("/better_stats/favorites/toggle/public_metric", status=401)
        assert response.status_code == 401

    def test_toggle_favorite_unknown_metric(self, app: Any, sysadmin: dict[str, Any]) -> None:
        response = app.post(
            "/better_stats/favorites/toggle/missing",
            headers={"Authorization": sysadmin["token"]},
            status=404,
        )
        assert response.status_code == 404

    def test_toggle_favorite_round_trip(
        self,
        app: Any,
        sysadmin: dict[str, Any],
        public_metric_only: Any,
    ) -> None:
        headers = {"Authorization": sysadmin["token"]}

        response = app.post("/better_stats/favorites/toggle/public_metric", headers=headers)
        assert response.status_code == 200
        body = json.loads(response.body)
        assert body["is_favorite"] is True
        assert UserFavorite.get(sysadmin["id"], "public_metric") is not None

        response = app.post("/better_stats/favorites/toggle/public_metric", headers=headers)
        body = json.loads(response.body)
        assert body["is_favorite"] is False
        assert UserFavorite.get(sysadmin["id"], "public_metric") is None


@pytest.mark.usefixtures("with_plugins", "clean_db")
class TestMetricFeatures:
    def test_stat_data_served(self, app: Any, plain_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/plain_metric")
        body = json.loads(response.body)
        assert body["type"] == const.VisualizationType.STAT.value
        assert body["data"] == {"value": 12, "caption": "across 4 organizations"}

    @pytest.mark.usefixtures("clean_redis")
    def test_stat_data_with_trend_served(self, app: Any, plain_metric_only: Any) -> None:
        payload = {
            "value": "1,041",
            "secondary": {"value": "/ 1284", "suffix": "total"},
            "caption": "81% active",
            "trend": {"direction": "up", "text": "+ 12% last month", "icon": "fa-solid fa-arrow-trend-up"},
        }
        with mock.patch.object(PlainStatMetric, "get_stat_data", return_value=payload):
            response = app.get("/better_stats/metric/plain_metric", query_string={"refresh": "true"})
        assert json.loads(response.body)["data"] == payload

    def test_dashboard_omits_title_icon_when_empty(
        self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any
    ) -> None:
        with mock.patch.object(PlainStatMetric, "icon", ""):
            body = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]}).body
        match = re.search(r'<span class="metric-title-group"[^>]*>(.*?)</span>\s*</div>', body, re.DOTALL)
        assert match is not None
        assert "<i " not in match.group(1)

    def test_dashboard_hides_controls(self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any) -> None:
        response = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]})
        assert 'data-metric="plain_metric"' in response.body
        assert "metric-card--plain" in response.body
        for control in ("favorite-btn", "refresh-metric", "share-metric", "metric-actions-btn", "metric-footer"):
            assert control not in response.body

    def test_dashboard_shows_controls_by_default(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        response = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]})
        for control in ("favorite-btn", "refresh-metric", "share-metric", "metric-actions-btn", "metric-footer"):
            assert control in response.body
        assert "metric-card--plain" not in response.body

    def test_plain_metric_in_strip(self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any) -> None:
        MetricRegistry.register("public_metric", PublicMetric)

        body = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]}).body
        strip = body.index('class="stats-strip"')
        grid = body.index('class="stats-grid"', strip)

        assert strip < body.index('data-metric="plain_metric"') < grid
        assert body.index('data-metric="public_metric"') > grid

    def test_no_strip_without_plain_metrics(self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any) -> None:
        body = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]}).body
        assert "stats-strip" not in body

    def test_settings_hide_spans_outside_grid(self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any) -> None:
        body = app.get("/better_stats/settings", headers={"Authorization": sysadmin["token"]}).body
        assert ">Auto<" in body
        assert 'data-field="col_span"' not in body
        assert 'data-field="row_span"' not in body

    def test_export_refused(self, app: Any, plain_metric_only: Any) -> None:
        response = app.get("/better_stats/export/plain_metric?format=csv", status=403)
        assert response.status_code == 403

    def test_embed_refused(self, app: Any, plain_metric_only: Any) -> None:
        response = app.get("/better_stats/embed/plain_metric", status=404)
        assert response.status_code == 404

    def test_embed_allowed_with_share_only(self, app: Any, plain_metric_only: Any) -> None:
        with mock.patch.object(PlainStatMetric, "features", frozenset({const.MetricFeature.SHARE})):
            response = app.get("/better_stats/embed/plain_metric")
        assert response.status_code == 200

    def test_favorite_refused(self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any) -> None:
        response = app.post(
            "/better_stats/favorites/toggle/plain_metric",
            headers={"Authorization": sysadmin["token"]},
            status=400,
        )
        assert response.status_code == 400
        assert UserFavorite.get(sysadmin["id"], "plain_metric") is None

    def test_existing_favorite_can_be_removed(self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any) -> None:
        UserFavorite.add(sysadmin["id"], "plain_metric")

        response = app.post(
            "/better_stats/favorites/toggle/plain_metric",
            headers={"Authorization": sysadmin["token"]},
        )
        assert json.loads(response.body)["is_favorite"] is False

    def test_favorites_group_skips_metric_without_feature(
        self, app: Any, sysadmin: dict[str, Any], plain_metric_only: Any
    ) -> None:
        UserFavorite.add(sysadmin["id"], "plain_metric")

        response = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]})
        assert 'data-content-id="fav-plain_metric"' not in response.body


@pytest.mark.usefixtures("with_plugins")
class TestSettingsEndpoints:
    def test_settings_anonymous_forbidden(self, app: Any) -> None:
        response = app.get("/better_stats/settings", status=403)
        assert response.status_code == 403

    def test_settings_user_forbidden(self, app: Any, user: dict[str, Any]) -> None:
        response = app.get(
            "/better_stats/settings",
            headers={"Authorization": user["token"]},
            status=403,
        )
        assert response.status_code == 403

    def test_settings_sysadmin_allowed(self, app: Any, sysadmin: dict[str, Any]) -> None:
        response = app.get(
            "/better_stats/settings",
            headers={"Authorization": sysadmin["token"]},
        )
        assert response.status_code == 200

    def test_clear_metric_cache_unknown(self, app: Any, sysadmin: dict[str, Any]) -> None:
        response = app.post(
            "/better_stats/settings/cache/clear/missing",
            headers={"Authorization": sysadmin["token"]},
            status=404,
        )
        assert response.status_code == 404

    def test_clear_metric_cache(self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any) -> None:
        with mock.patch("ckanext.better_stats.metrics.base.cache"):
            response = app.post(
                "/better_stats/settings/cache/clear/public_metric",
                headers={"Authorization": sysadmin["token"]},
            )
        assert response.status_code == 200
        assert json.loads(response.body)["cleared"] == "public_metric"

    def test_clear_all_caches(self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any) -> None:
        with mock.patch("ckanext.better_stats.metrics.base.cache"):
            response = app.post(
                "/better_stats/settings/cache/clear",
                headers={"Authorization": sysadmin["token"]},
            )
        body = json.loads(response.body)
        assert body["cleared"] == ["public_metric"]

    def test_reset_all_configs(self, app: Any, sysadmin: dict[str, Any]) -> None:
        MetricConfig.upsert("any_metric", enabled=False)
        response = app.post(
            "/better_stats/settings/reset",
            headers={"Authorization": sysadmin["token"]},
        )
        assert json.loads(response.body)["reset"] is True
        assert MetricConfig.for_metric("any_metric") is None

    def test_update_metric_config_validation_error(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        response = app.post(
            "/better_stats/settings/metric/public_metric",
            data=json.dumps({"col_span": 99}),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
            status=400,
        )
        assert response.status_code == 400

    def test_update_metric_config_not_found(self, app: Any, sysadmin: dict[str, Any]) -> None:
        response = app.post(
            "/better_stats/settings/metric/missing",
            data=json.dumps({"col_span": 2}),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
            status=404,
        )
        assert response.status_code == 404

    def test_update_metric_config_success(self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any) -> None:
        response = app.post(
            "/better_stats/settings/metric/public_metric",
            data=json.dumps({"col_span": 4, "enabled": False}),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
        )
        body = json.loads(response.body)
        assert body["col_span"] == 4
        assert body["enabled"] is False

    def test_batch_update_order_invalid_payload(self, app: Any, sysadmin: dict[str, Any]) -> None:
        response = app.post(
            "/better_stats/settings/batch-order",
            data=json.dumps({"not": "a list"}),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
            status=400,
        )
        assert response.status_code == 400

    def test_batch_update_order_unknown_metric(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        response = app.post(
            "/better_stats/settings/batch-order",
            data=json.dumps([{"metric_name": "missing", "order": 1}]),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
            status=400,
        )
        assert response.status_code == 400

    def test_batch_update_order_invalid_order(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        response = app.post(
            "/better_stats/settings/batch-order",
            data=json.dumps([{"metric_name": "public_metric", "order": "bad"}]),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
            status=400,
        )
        assert response.status_code == 400

    def test_batch_update_order_success(self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any) -> None:
        response = app.post(
            "/better_stats/settings/batch-order",
            data=json.dumps([{"metric_name": "public_metric", "order": 999}]),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
        )
        assert response.status_code == 200
        cfg = MetricConfig.for_metric("public_metric")
        assert cfg is not None
        assert cfg.order == 999

    def test_batch_update_order_updates_existing(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        MetricConfig.upsert("public_metric", order=1)
        response = app.post(
            "/better_stats/settings/batch-order",
            data=json.dumps([{"metric_name": "public_metric", "order": 50}]),
            content_type="application/json",
            headers={"Authorization": sysadmin["token"]},
        )
        assert response.status_code == 200
        cfg = MetricConfig.for_metric("public_metric")
        assert cfg is not None
        assert cfg.order == 50


@pytest.mark.usefixtures("with_plugins", "clean_db", "clean_redis")
class TestMetricFiltersEndpoints:
    def test_default_filter(self, app: Any, filtered_metric_only: Any) -> None:
        body = json.loads(app.get("/better_stats/metric/filtered_metric").body)
        assert body["data"]["rows"] == [["all"]]
        assert body["caption"] == "showing all"
        assert body["filters"] == {"period": ""}

    def test_selected_filter(self, app: Any, filtered_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/filtered_metric", query_string={"filter.period": "2026-q1"})
        body = json.loads(response.body)
        assert body["data"]["rows"] == [["2026-q1"]]
        assert body["caption"] == "showing 2026-q1"
        assert body["filters"] == {"period": "2026-q1"}

    def test_unknown_filter_value_falls_back(self, app: Any, filtered_metric_only: Any) -> None:
        response = app.get("/better_stats/metric/filtered_metric", query_string={"filter.period": "bogus"})
        assert json.loads(response.body)["data"]["rows"] == [["all"]]

    def test_selections_cached_apart(self, app: Any, filtered_metric_only: Any) -> None:
        app.get("/better_stats/metric/filtered_metric", query_string={"filter.period": "2026-q1"})
        body = json.loads(app.get("/better_stats/metric/filtered_metric").body)
        assert body["data"]["rows"] == [["all"]]

    def test_batch_serves_defaults(self, app: Any, filtered_metric_only: Any) -> None:
        body = json.loads(app.get("/better_stats/metrics?names=filtered_metric").body)
        assert body["metrics"]["filtered_metric"]["caption"] == "showing all"

    def test_export_follows_filter(self, app: Any, filtered_metric_only: Any) -> None:
        response = app.get(
            "/better_stats/export/filtered_metric", query_string={"format": "csv", "filter.period": "2026-q1"}
        )
        assert "2026-q1" in response.body

    def test_metric_without_caption(self, app: Any, public_metric_only: Any) -> None:
        body = json.loads(app.get("/better_stats/metric/public_metric").body)
        assert body["caption"] is None
        assert body["filters"] == {}

    def test_dashboard_renders_filter(self, app: Any, sysadmin: dict[str, Any], filtered_metric_only: Any) -> None:
        body = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]}).body
        assert 'class="metric-subheader"' in body
        assert 'data-filter="period"' in body
        assert 'metric-filter-group">2026</h6>' in body
        assert 'data-value="2026-q1"' in body

    def test_dashboard_no_subheader_without_filters(
        self, app: Any, sysadmin: dict[str, Any], public_metric_only: Any
    ) -> None:
        body = app.get("/better_stats/dashboard", headers={"Authorization": sysadmin["token"]}).body
        assert "metric-subheader" not in body

    def test_embed_preselects_filter(self, app: Any, filtered_metric_only: Any) -> None:
        body = app.get("/better_stats/embed/filtered_metric", query_string={"filter.period": "2026-q1"}).body
        assert re.search(r'data-filter="period"\s+data-value="2026-q1"', body)


@pytest.mark.usefixtures("with_plugins", "clean_db", "clean_index", "clean_redis")
class TestPermissionDependentCache:
    @pytest.mark.parametrize(
        "metric_name", ["resources_by_format", "top_tags", "datasets_without_resources", "stale_datasets"]
    )
    def test_search_metrics_cached_per_user(self, metric_name: str) -> None:
        metric = MetricRegistry.get_metric(metric_name)
        assert metric is not None
        assert metric.scope is const.MetricScope.USER

    def test_private_tags_not_served_to_others(
        self, app: Any, sysadmin: dict[str, Any], organization: dict[str, Any], dataset_factory: Any
    ) -> None:
        dataset_factory(owner_org=organization["id"], private=True, tags=[{"name": "secret"}])
        dataset_factory(owner_org=organization["id"], tags=[{"name": "public"}])

        def tags(**kwargs: Any) -> set[str]:
            body = json.loads(app.get("/better_stats/metric/top_tags", query_string={"type": "table"}, **kwargs).body)
            return {row[0]["text"] for row in body["data"]["rows"]}

        assert tags(headers={"Authorization": sysadmin["token"]}) == {"secret", "public"}
        assert tags() == {"public"}
