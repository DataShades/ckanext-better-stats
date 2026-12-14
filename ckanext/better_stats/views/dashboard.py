import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, cast

from flask import Blueprint, Response, jsonify, make_response
from flask.views import MethodView
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

import ckan.plugins.toolkit as tk

from ckanext.better_stats import const
from ckanext.better_stats.metrics.base import MetricBase, MetricRegistry
from ckanext.better_stats.model import UserFavorite

bp = Blueprint("better_stats", __name__, url_prefix="/better_stats")


def _can_read_metric(metric: MetricBase) -> bool:
    """Return True if the current user passes ``better_stats_read_metric``."""
    try:
        tk.check_access(
            "better_stats_read_metric",
            {"user": tk.current_user.name},
            {"metric_name": metric.name},
        )
    except tk.NotAuthorized:
        return False
    return True


class BetterStatsDashboardView(MethodView):
    def get(self) -> str | Response:
        try:
            tk.check_access("better_stats_view_dashboard", {"user": tk.current_user.name})
        except tk.NotAuthorized:
            tk.abort(403, tk._("Access denied"))

        metrics = MetricRegistry.get_enabled_metrics()

        accessible_metrics = [metric for metric in metrics if _can_read_metric(metric)]

        # Build per-group buckets (preserve insertion order)
        groups_rows: dict[str, list] = {}
        groups_meta: dict[str, Any] = {}
        for metric in accessible_metrics:
            g = metric.group
            groups_rows.setdefault(g.name, []).append(metric)
            groups_meta[g.name] = g

        groups = [(groups_meta[name], group_metrics) for name, group_metrics in groups_rows.items()]

        # Load authenticated user's favorites; always prepend the favorites group
        user_favorites = (
            UserFavorite.metric_names_for_user(tk.current_user.id) if not tk.current_user.is_anonymous else set()
        )

        # A metric favorited before its favorite feature was switched off has no
        # star left to un-favorite it with, so keep it out of the group.
        fav_metrics = [
            m for m in accessible_metrics if m.name in user_favorites and m.has_feature(const.MetricFeature.FAVORITE)
        ]
        groups = [(const.FAVORITES_GROUP, fav_metrics)] + groups

        # Pre-select the group from ``?group=<name>`` so filtered views are shareable.
        active_group = tk.request.args.get("group", "all")
        if active_group not in {g.name for g, _ in groups}:
            active_group = "all"

        return tk.render(
            "better_stats/dashboard.html",
            extra_vars={
                "accessible_metrics": accessible_metrics,
                "groups": groups,
                "user_favorites": user_favorites,
                "active_group": active_group,
            },
        )


def get_metrics_batch() -> Response:
    """Return visualization data for multiple metrics in one request.

    Query parameters:
        names   - comma-separated list of metric names (required)
        refresh - if truthy, invalidate cache for every requested metric
    """
    raw_names = tk.request.args.get("names", "")
    names = [n.strip() for n in raw_names.split(",") if n.strip()]

    if not names:
        return make_response(jsonify({"error": tk._("No metric names provided")}), 400)

    refresh = tk.asbool(tk.request.args.get("refresh", False))

    results: dict[str, Any] = {}
    errors: dict[str, str] = {}

    for name in names:
        metric = MetricRegistry.get_metric(name)

        if not metric or not _can_read_metric(metric):
            errors[name] = tk._("Not found or not accessible")
            continue

        viz_type = metric.default_visualization_id

        if refresh:
            metric.refresh_cache()

        try:
            data = metric.get_viz_data(viz_type)
        except Exception as exc:  # noqa: BLE001
            errors[name] = str(exc)
            continue

        results[name] = _metric_payload(metric, viz_type, data)

    return jsonify({"metrics": results, "errors": errors})


def _metric_payload(metric: MetricBase, viz_type: str, data: Any) -> dict[str, Any]:
    """Return the JSON payload of a metric's visualization data.

    ``caption`` is the metric's caption (``None`` without one) and ``filters``
    the selected value of each of its filters.
    """
    return {
        "name": metric.name,
        "title": metric.title,
        "description": metric.description,
        "caption": metric.get_cached_caption(),
        "filters": {f.name: metric.get_filter_value(f.name) for f in metric.filters},
        "data": data,
        "type": viz_type,
        "supported_visualizations": [v.name for v in metric.get_visualizations()],
        "default_visualization": metric.default_visualization_id,
        "supported_export_formats": list(metric.supported_export_formats),
    }


def get_metric_data(metric_name: str) -> Response:
    """Return visualization data for a single metric."""
    metric = MetricRegistry.get_metric(metric_name)

    if not metric:
        return make_response(jsonify({"error": tk._("Metric not found")}), 404)

    if not _can_read_metric(metric):
        return make_response(jsonify({"error": tk._("Access denied")}), 403)

    metric.apply_filters(tk.request.args)

    requested = tk.request.args.get("type", metric.default_visualization_id)
    refresh = tk.asbool(tk.request.args.get("refresh", False))

    # Fall back to the metric's default when the requested type is unknown or
    # unsupported.  Visualization ids are plain strings now (built-in or
    # extension-registered), so no strict enum parsing is needed.
    viz_type = requested if metric.supports_visualization(requested) else metric.default_visualization_id

    if refresh:
        metric.refresh_cache()

    try:
        data = metric.get_viz_data(viz_type)
    except ValueError as e:
        return make_response(jsonify({"error": str(e)}), 500)

    return jsonify(_metric_payload(metric, viz_type, data))


def embed_metric(metric_name: str) -> Response:
    """Return a self-contained HTML page for embedding in an iframe."""
    metric = MetricRegistry.get_metric(metric_name)

    if not metric or not metric.can_embed():
        tk.abort(404)

    # TODO: We have an extra check in the JS already.
    # If we will do it here, the 403 page will be shown for a user
    # Now we show a metric with `Access denied` body, but we expose a few
    # metric metadata (e.g. title) which can be a security issue for some metrics?
    # if not _can_read_metric(metric):
    #     tk.abort(403, tk._("Access denied"))

    viz_type = tk.request.args.get("viz", metric.default_visualization_id)
    # Preselect the card's filters; the page loads the data with the same values.
    metric.apply_filters(tk.request.args)

    resp = make_response(
        tk.render(
            "better_stats/embed.html",
            {
                "metric": metric,
                "viz_type": viz_type,
                "metric_api_url": tk.url_for(
                    "better_stats.get_metric_data",
                    metric_name=metric_name,
                    _external=True,
                ),
            },
        )
    )

    # Allow the page to be framed from any origin (operators can restrict
    # this via a reverse-proxy CSP header if needed).
    resp.headers["Content-Security-Policy"] = "frame-ancestors *"

    return resp


def export_metric(metric_name: str) -> Response:
    """Export metric data."""
    metric = MetricRegistry.get_metric(metric_name)

    if not metric:
        return make_response(jsonify({"error": tk._("Metric not found")}), 404)

    try:
        tk.check_access(
            "better_stats_export_metric",
            {"user": tk.current_user.name},
            {"metric_name": metric.name},
        )
    except tk.NotAuthorized:
        return make_response(jsonify({"error": tk._("Export not available")}), 403)

    format_type = tk.request.args.get("format", const.ExportFormat.CSV.value)

    if format_type not in metric.supported_export_formats:
        return make_response(jsonify({"error": tk._("Unsupported format")}), 400)

    metric.apply_filters(tk.request.args)

    return MetricExporter(
        metric, f"{metric_name}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}", format_type
    ).export_metric()


class MetricExporter:
    def __init__(self, metric: MetricBase, filename: str, format_type: str) -> None:
        self.metric = metric
        self.filename = filename
        self.format_type = format_type
        self.data = metric.get_export_data()

    def export_metric(self) -> Response:
        if self.format_type == const.ExportFormat.CSV.value:
            return self._export_as_csv()
        if self.format_type == const.ExportFormat.JSON.value:
            return self._export_as_json()
        if self.format_type == const.ExportFormat.XLSX.value:
            return self._export_as_xlsx()
        return make_response(jsonify({"error": tk._("Unsupported format")}), 400)

    def _set_attachment(self, response: Response, ext: str) -> None:
        # Werkzeug's Headers.set() handles RFC 6266 quoting and emits a
        # filename* fallback for non-ASCII characters automatically.
        response.headers.set(
            "Content-Disposition",
            "attachment",
            filename=f"{self.filename}.{ext}",
        )

    def _export_as_csv(self) -> Response:
        output = io.StringIO()
        writer = csv.writer(output, quoting=csv.QUOTE_ALL)
        writer.writerow(self.data.get("headers", []))
        writer.writerows(
            [cell.get("text", "") if isinstance(cell, dict) else cell for cell in row]
            for row in self.data.get("rows", [])
        )

        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv"
        self._set_attachment(response, "csv")

        return response

    def _export_as_json(self) -> Response:
        envelope = {
            "metric": self.metric.name,
            "title": self.metric.title,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "site_url": tk.config.get("ckan.site_url", ""),
            "data": self.data,
        }
        response = make_response(json.dumps(envelope, indent=2))
        response.headers["Content-Type"] = "application/json"
        self._set_attachment(response, "json")

        return response

    def _export_as_xlsx(self) -> Response:
        wb = Workbook()
        ws = cast(Worksheet, wb.active)
        ws.title = self.metric.title[:31]  # Excel sheet name limit

        headers = self.data.get("headers", [])
        rows = self.data.get("rows", [])

        if headers:
            ws.append(headers)

            for cell in ws[1]:
                cell.font = Font(bold=True)

        for row in rows:
            ws.append([cell.get("text", "") if isinstance(cell, dict) else cell for cell in row])

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        response = make_response(output.read())
        response.headers["Content-Type"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self._set_attachment(response, "xlsx")

        return response


def toggle_favorite(metric_name: str) -> Response:
    """Toggle a metric in the current user's favorites. Returns JSON."""
    if tk.current_user.is_anonymous:
        return make_response(jsonify({"error": tk._("Not authenticated")}), 401)

    user_id = tk.current_user.id
    existing = UserFavorite.get(user_id, metric_name)

    if existing:
        existing.remove()
        return jsonify({"is_favorite": False, "metric_name": metric_name})

    metric = MetricRegistry.get_metric(metric_name)

    if not metric:
        return make_response(jsonify({"error": tk._("Metric not found")}), 404)

    if not _can_read_metric(metric):
        return make_response(jsonify({"error": tk._("Access denied")}), 403)

    if not metric.has_feature(const.MetricFeature.FAVORITE):
        return make_response(jsonify({"error": tk._("This metric cannot be favorited")}), 400)

    UserFavorite.add(user_id, metric_name)

    return jsonify(
        {
            "is_favorite": True,
            "metric_name": metric_name,
            "card_html": tk.render(
                "better_stats/metric_card.html",
                extra_vars={
                    "metric": metric,
                    "embed": False,
                    "is_favorite": True,
                    "content_id_prefix": "fav-",
                },
            ),
        }
    )


bp.add_url_rule("/dashboard", view_func=BetterStatsDashboardView.as_view("dashboard"))
bp.add_url_rule("/metrics", view_func=get_metrics_batch)
bp.add_url_rule("/metric/<metric_name>", view_func=get_metric_data)
bp.add_url_rule("/embed/<metric_name>", view_func=embed_metric)
bp.add_url_rule("/export/<metric_name>", view_func=export_metric)
bp.add_url_rule("/favorites/toggle/<metric_name>", view_func=toggle_favorite, methods=["POST"])
