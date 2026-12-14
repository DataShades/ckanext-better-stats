from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest import mock

import pytest

from ckanext.better_stats.metrics import (
    DatasetCountMetric,
    DatasetCreationHistoryMetric,
    DatasetsByOrganizationMetric,
    DatasetsWithoutResourcesMetric,
    MetricBase,
    ResourcesByFormatMetric,
    StaleDatasetsMetric,
    TopTagsMetric,
)
from ckanext.better_stats.metrics.dataset_metrics import organization_filter


@pytest.mark.usefixtures("with_request_context", "with_plugins", "clean_db", "clean_index")
class TestDatasetCountMetric:
    def test_dataset_count_metric(self, dataset_factory: Any) -> None:
        dataset_factory()
        dataset_factory()

        metric = DatasetCountMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            count = metric.get_data()
            assert count == 2

    def test_dataset_count_table_data(self, dataset_factory: Any) -> None:
        dataset_factory()

        metric = DatasetCountMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            table_data = metric.get_table_data()

            assert "headers" in table_data
            assert table_data["rows"][0][1] == 1


@pytest.mark.usefixtures("with_request_context", "with_plugins", "clean_db", "clean_index")
class TestDatasetMetricsBranches:
    def test_datasets_by_organization_get_data(self, dataset_factory: Any, organization_factory: Any) -> None:
        org = organization_factory()
        dataset_factory(owner_org=org["id"])

        metric = DatasetsByOrganizationMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            data = metric.get_data()

        assert isinstance(data, list)
        chart = metric.get_chart_data()
        assert chart["series"][0]["type"] == "pie"
        table = metric.get_table_data()
        assert "headers" in table

    def test_dataset_creation_history_returns_empty_when_no_data(self) -> None:
        metric = DatasetCreationHistoryMetric()
        no_docs = mock.Mock(docs=[])
        with (
            mock.patch("ckan.plugins.toolkit.current_user") as mock_user,
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.make_connection"),
            mock.patch(
                "ckanext.better_stats.metrics.dataset_metrics.solr_search",
                return_value=no_docs,
            ),
        ):
            mock_user.name = "sysadmin"
            assert metric.get_data() == []
            assert metric.get_chart_data()["series"][0]["type"] == "line"
            assert metric.get_table_data()["headers"]

    def test_resources_by_format_aggregates(self) -> None:
        metric = ResourcesByFormatMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            data = metric.get_data()
            chart = metric.get_chart_data()
            table = metric.get_table_data()
        assert isinstance(data, list)
        assert chart["series"][0]["type"] == "pie"
        assert table["headers"]

    def test_top_tags(self) -> None:
        metric = TopTagsMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            data = metric.get_data()
            chart = metric.get_chart_data()
            table = metric.get_table_data()
        assert isinstance(data, list)
        assert chart["series"][0]["type"] == "bar"
        assert table["headers"]

    def test_datasets_without_resources_card_and_table(self) -> None:
        metric = DatasetsWithoutResourcesMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            data = metric.get_data()
            card = metric.get_card_data()
            table = metric.get_table_data()
            export = metric.get_export_data()
        assert isinstance(data, list)
        assert card["value"] == len(data)
        assert table["headers"]
        assert export["headers"]

    def test_stale_datasets_card_and_table(self) -> None:
        metric = StaleDatasetsMetric()
        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            data = metric.get_data()
            card = metric.get_card_data()
            table = metric.get_table_data()
            export = metric.get_export_data()
        assert isinstance(data, list)
        assert card["value"] == len(data)
        assert table["headers"]
        assert export == table


def _facet_counts(*pairs: tuple[str, int]) -> mock.Mock:
    """A SOLR response with ``metadata_created`` range-facet counts."""
    flat = [item for date, count in pairs for item in (date, count)]
    return mock.Mock(docs=[], facets={"facet_ranges": {"metadata_created": {"counts": flat}}})


@pytest.mark.usefixtures("with_request_context")
class TestDatasetCreationHistoryFilter:
    def _metric(self, period: str) -> DatasetCreationHistoryMetric:
        metric = DatasetCreationHistoryMetric()
        metric.apply_filters({"filter.period": period})
        return metric

    def test_filter_options(self) -> None:
        (period,) = DatasetCreationHistoryMetric().filters

        assert period.name == "period"
        assert period.default == ""
        assert [o.value for o in period.options] == ["", "30d", "90d", "12m"]

    @pytest.mark.parametrize(
        ("period", "start"),
        [("30d", "NOW/DAY-29DAYS"), ("90d", "NOW/DAY-89DAYS"), ("12m", "NOW/DAY-1YEAR+1DAY")],
    )
    def test_period_starts_the_range(self, period: str, start: str) -> None:
        response = _facet_counts(("2026-12-01T00:00:00Z", 2), ("2026-12-02T00:00:00Z", 0), ("2026-12-03T00:00:00Z", 1))

        with (
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.make_connection"),
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.solr_search", return_value=response) as search,
        ):
            metric = self._metric(period)
            data = metric.get_data()
            caption = metric.get_caption()
            metric.get_chart_data()

        # one range query, no lookup of the oldest dataset, run once for data, caption and chart
        search.assert_called_once()
        assert search.call_args.kwargs["facet.range.start"] == start
        assert data == [{"day": "01 December 2026", "count": 2}, {"day": "03 December 2026", "count": 1}]
        assert caption == "3 datasets created"

    def test_all_time_starts_at_oldest_dataset(self) -> None:
        oldest = mock.Mock(docs=[{"metadata_created": "2020-05-01T10:00:00Z"}])
        response = _facet_counts(("2020-05-01T00:00:00Z", 1))

        with (
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.make_connection"),
            mock.patch(
                "ckanext.better_stats.metrics.dataset_metrics.solr_search", side_effect=[oldest, response]
            ) as search,
        ):
            metric = self._metric("")
            assert metric.get_caption() == "1 dataset created"

        assert search.call_args.kwargs["facet.range.start"] == "2020-05-01T10:00:00Z"

    def test_unknown_period_is_all_time(self) -> None:
        assert self._metric("5y").get_filter_value("period") == ""

    def test_caption_without_datasets(self) -> None:
        with (
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.make_connection"),
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.solr_search", return_value=mock.Mock(docs=[])),
        ):
            assert self._metric("").get_caption() == "0 datasets created"


@pytest.mark.usefixtures("with_request_context", "with_plugins", "clean_db", "clean_index")
class TestDatasetCreationHistoryPeriod:
    def test_last_30_days_counts_new_datasets(self, dataset_factory: Any) -> None:
        dataset_factory()
        dataset_factory()

        metric = DatasetCreationHistoryMetric()
        metric.apply_filters({"filter.period": "30d"})

        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            assert metric.get_caption() == "2 datasets created"


@pytest.fixture
def two_organizations(organization_factory: Any, dataset_factory: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Organizations "Beta" and "Alpha", each with one dataset with a resource and one without.

    Alpha's datasets are tagged ``alpha`` with CSV resources, Beta's ``beta`` with JSON.
    """
    beta = organization_factory(title="Beta")
    alpha = organization_factory(title="Alpha")

    for org, tag, fmt in ((alpha, "alpha", "CSV"), (beta, "beta", "JSON")):
        dataset_factory(owner_org=org["id"], tags=[{"name": tag}], resources=[{"url": "http://x", "format": fmt}])
        dataset_factory(owner_org=org["id"], tags=[{"name": tag}], resources=[])

    return alpha, beta


def _filtered(metric: MetricBase, **filters: str) -> MetricBase:
    metric.apply_filters({f"filter.{name}": value for name, value in filters.items()})
    return metric


@pytest.mark.usefixtures("with_request_context", "with_plugins", "clean_db", "clean_index")
class TestOrganizationFilter:
    def test_options(self, two_organizations: tuple[dict[str, Any], dict[str, Any]]) -> None:
        alpha, beta = two_organizations

        options = [(o.value, o.label) for o in organization_filter().options]

        assert options == [("", "All organizations"), (alpha["name"], "Alpha"), (beta["name"], "Beta")]

    def test_unknown_organization_is_all(self, two_organizations: Any) -> None:
        assert _filtered(TopTagsMetric(), organization="missing").get_filter_value("organization") == ""

    def test_top_tags(self, two_organizations: tuple[dict[str, Any], dict[str, Any]]) -> None:
        alpha, _ = two_organizations

        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            everywhere = {item["tag"] for item in TopTagsMetric().get_data()}
            in_alpha = {item["tag"] for item in _filtered(TopTagsMetric(), organization=alpha["name"]).get_data()}

        assert everywhere == {"alpha", "beta"}
        assert in_alpha == {"alpha"}

    def test_resources_by_format(self, two_organizations: tuple[dict[str, Any], dict[str, Any]]) -> None:
        alpha, _ = two_organizations

        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            everywhere = ResourcesByFormatMetric()
            in_alpha = _filtered(ResourcesByFormatMetric(), organization=alpha["name"])

            assert {item["format"] for item in everywhere.get_data()} == {"CSV", "JSON"}
            assert everywhere.get_caption() == "2 formats"
            assert [item["format"] for item in in_alpha.get_data()] == ["CSV"]
            assert in_alpha.get_caption() == "1 format"

    def test_datasets_without_resources(self, two_organizations: tuple[dict[str, Any], dict[str, Any]]) -> None:
        alpha, _ = two_organizations

        with mock.patch("ckan.plugins.toolkit.current_user") as mock_user:
            mock_user.name = "sysadmin"
            everywhere = DatasetsWithoutResourcesMetric()
            in_alpha = _filtered(DatasetsWithoutResourcesMetric(), organization=alpha["name"])

            assert len(everywhere.get_data()) == 2
            assert everywhere.get_caption() == "2 of 4 datasets"
            assert len(in_alpha.get_data()) == 1
            assert in_alpha.get_caption() == "1 of 2 datasets"


@pytest.mark.usefixtures("with_request_context")
class TestStaleDatasetsFilter:
    @pytest.mark.parametrize(("value", "days"), [("", 365), ("6m", 182), ("1y", 365), ("2y", 730), ("bogus", 365)])
    def test_cutoff(self, value: str, days: int) -> None:
        metric = _filtered(StaleDatasetsMetric(), not_updated_in=value)

        with mock.patch("ckanext.better_stats.metrics.dataset_metrics._search_all", return_value=[]) as search:
            metric.get_data()

        (fq,) = search.call_args.args[0]
        cutoff = datetime.strptime(fq, "metadata_modified:[* TO %Y-%m-%dT%H:%M:%SZ]")
        expected = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
        assert abs(cutoff - expected) < timedelta(minutes=1)

    def test_caption(self) -> None:
        stale = {"name": "a", "title": "A", "dataset_type": "dataset", "metadata_modified": "2020-01-01T00:00:00"}

        with (
            mock.patch("ckanext.better_stats.metrics.dataset_metrics._search_all", return_value=[stale]) as search,
            mock.patch("ckanext.better_stats.metrics.dataset_metrics.count_datasets", return_value=7),
        ):
            metric = StaleDatasetsMetric()
            assert metric.get_caption() == "1 of 7 datasets"
            assert metric.get_card_data()["value"] == 1

        # the search runs once for the caption and the card
        search.assert_called_once()
