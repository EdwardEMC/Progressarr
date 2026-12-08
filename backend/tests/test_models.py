from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models import DownloadStatus, RecentImportFilters


def test_filter_defaults() -> None:
    filters = RecentImportFilters()

    assert filters.sort == "imported_at"
    assert filters.sort_direction == "desc"
    assert filters.from_date is None


def test_naive_dates_become_utc() -> None:
    filters = RecentImportFilters(
        from_date=datetime(2026, 1, 1, 12),
        to_date=datetime(2026, 1, 2, 12),
    )

    assert filters.from_date == datetime(2026, 1, 1, 12, tzinfo=UTC)
    assert filters.to_date == datetime(2026, 1, 2, 12, tzinfo=UTC)


def test_aware_dates_keep_their_offset() -> None:
    plus_two = timezone(timedelta(hours=2))

    filters = RecentImportFilters(from_date=datetime(2026, 1, 1, 12, tzinfo=plus_two))

    assert filters.from_date is not None
    assert filters.from_date.utcoffset() == timedelta(hours=2)


def test_iso_strings_are_parsed() -> None:
    filters = RecentImportFilters.model_validate(
        {"from_date": "2026-01-01T00:00:00", "to_date": "2026-01-01T00:00:00Z"}
    )

    assert filters.from_date == filters.to_date


@pytest.mark.parametrize(
    "values",
    [
        {"media_type": "music"},
        {"source": "lidarr"},
        {"sort": "random"},
        {"sort_direction": "up"},
    ],
)
def test_invalid_filter_values(values: dict) -> None:
    with pytest.raises(ValidationError):
        RecentImportFilters.model_validate(values)


def test_download_status_serialises_as_string() -> None:
    assert DownloadStatus.IMPORT_PENDING == "import_pending"
    assert str(DownloadStatus.FAILED) == "failed"
