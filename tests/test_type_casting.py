from datetime import datetime, timezone

from openf1.util.type_casting import cast


def test_cast_keeps_alpha_codes_as_strings():
    assert cast("MON") == "MON"
    assert cast("ESP") == "ESP"
    assert cast("SUN") == "SUN"
    assert cast("MAR") == "MAR"


def test_cast_still_parses_dates_with_digits():
    result = cast("2026-05-24T13:00:00Z")
    assert isinstance(result, datetime)
    assert result == datetime(2026, 5, 24, 13, 0, tzinfo=timezone.utc)
