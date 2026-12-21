import pandas as pd
import pytest

from src.merge_weather import merge_weather


def _table(fips, starts, rain):
    return pd.DataFrame({"fips_code": fips, "start": pd.to_datetime(starts),
                         "rain_mm_after": rain})


def test_merge_joins_files_and_keeps_shared_events_once(tmp_path):
    _table("26031", ["2025-03-29 03:45", "2025-04-01 10:00"], [12.6, 0.0]).to_parquet(
        tmp_path / "weather_alex.parquet")
    _table("39049", ["2025-03-29 05:00"], [3.0]).pipe(
        lambda d: pd.concat([d, _table("26031", ["2025-03-29 03:45"], [12.6])])).to_parquet(
        tmp_path / "weather_sam.parquet")
    merged, counts, dropped = merge_weather(tmp_path)
    assert counts == {"weather_alex.parquet": 2, "weather_sam.parquet": 2}
    assert dropped == 1
    assert len(merged) == 3
    assert pd.read_parquet(tmp_path / "weather.parquet").equals(merged)


def test_merge_ignores_its_own_output_and_needs_inputs(tmp_path):
    _table("26031", ["2025-03-29 03:45"], [1.0]).to_parquet(tmp_path / "weather.parquet")
    with pytest.raises(FileNotFoundError):
        merge_weather(tmp_path)


def test_merge_rejects_files_with_different_columns(tmp_path):
    _table("26031", ["2025-03-29 03:45"], [1.0]).to_parquet(tmp_path / "weather_alex.parquet")
    _table("26031", ["2025-03-29 03:45"], [1.0]).rename(
        columns={"rain_mm_after": "rain_mm"}).to_parquet(tmp_path / "weather_sam.parquet")
    with pytest.raises(ValueError, match="weather_sam"):
        merge_weather(tmp_path)
