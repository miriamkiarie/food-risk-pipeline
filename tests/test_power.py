from datetime import date

import httpx
import pytest
from fake_power import Server, csv_for

import agri.power as power
from agri.power import (
    CircuitOpenError,
    PowerClient,
    PowerError,
    Tile,
    build_params,
    chunk_path,
    compile_table,
    fetch_all,
    parse_power_csv,
    plan_requests,
    plan_tiles,
    probe_tile_sizes,
    resolve_end,
    validate_chunk,
    year_chunks,
)

KENYA = {"lat_min": -4.7, "lat_max": 5.0, "lon_min": 33.9, "lon_max": 41.9}


def client(server, **kw):
    sleeps = []
    c = PowerClient(delay=1.0, transport=server.transport, sleep=sleeps.append, **kw)
    c.sleeps = sleeps
    return c


def small_cfg(**over):
    cfg = {
        "bbox": {"lat_min": 0.0, "lat_max": 2.0, "lon_min": 36.0, "lon_max": 38.0},
        "parameters": ["PRECTOTCORR"],
        "community": "AG",
        "start": "2020-01-01",
        "end": "2021-01-31",
        "tile_degrees": 4.5,
    }
    cfg.update(over)
    return cfg


def test_kenya_tiles_cover_the_box_with_no_tile_over_the_limit():
    tiles = plan_tiles(**KENYA, max_deg=4.5)
    assert len(tiles) == 6
    assert all(
        t.lat_max - t.lat_min <= 4.5 + 1e-9 and t.lon_max - t.lon_min <= 4.5 + 1e-9 for t in tiles
    )
    assert min(t.lat_min for t in tiles) == -4.7 and max(t.lat_max for t in tiles) == 5.0
    assert min(t.lon_min for t in tiles) == 33.9 and max(t.lon_max for t in tiles) == 41.9


def test_tile_planning_rejects_bad_input():
    with pytest.raises(ValueError):
        plan_tiles(5, 1, 0, 1)


def test_year_chunks_cover_exactly_and_handle_leap_years():
    ch = year_chunks(date(1999, 7, 1), date(2001, 3, 15))
    assert [(a.year, b.year) for a, b in ch] == [(1999, 1999), (2000, 2000), (2001, 2001)]
    assert sum((b - a).days + 1 for a, b in ch) == (date(2001, 3, 15) - date(1999, 7, 1)).days + 1
    assert (ch[1][1] - ch[1][0]).days + 1 == 366


def test_params_use_one_parameter_csv_and_compact_dates():
    p = build_params(Tile(0, 4, 36, 40), "PRECTOTCORR", date(2020, 1, 1), date(2020, 12, 31))
    assert p["parameters"] == "PRECTOTCORR" and p["format"] == "CSV"
    assert p["start"] == "20200101" and p["end"] == "20201231" and "," not in p["parameters"]


def test_parse_handles_header_and_fill_values():
    text = csv_for(
        {
            "latitude-min": "0",
            "latitude-max": "1",
            "longitude-min": "36",
            "longitude-max": "37",
            "start": "20200101",
            "end": "20200301",
            "format": "CSV",
        }
    )
    df = parse_power_csv(text)
    assert list(df.columns) == ["LAT", "LON", "YEAR", "DOY", "PRECTOTCORR"]
    assert df["PRECTOTCORR"].isna().any() and not (df["PRECTOTCORR"] == -999).any()


@pytest.mark.parametrize("bad", ['{"messages": ["oops"]}', "<html>maintenance</html>", ""])
def test_parse_rejects_errors_and_junk(bad):
    with pytest.raises(PowerError):
        parse_power_csv(bad)


def test_retry_with_backoff_then_success():
    s = Server(statuses=[503, 503])
    c = client(s)
    assert "-END HEADER-" in c.fetch(
        build_params(Tile(0, 1, 36, 37), "PRECTOTCORR", date(2020, 1, 1), date(2020, 1, 2))
    )
    assert c.sleeps[:2] == [5, 10] and len(s.requests) == 3 and c.failures == 0


def test_retry_after_header_is_respected():
    s = Server(statuses=[429])
    c = client(s)
    c.fetch(build_params(Tile(0, 1, 36, 37), "PRECTOTCORR", date(2020, 1, 1), date(2020, 1, 1)))
    assert c.sleeps[0] == 7


def test_client_error_is_not_retried():
    s = Server(statuses=[400])
    c = client(s)
    with pytest.raises(PowerError, match="400"):
        c.fetch(build_params(Tile(0, 1, 36, 37), "PRECTOTCORR", date(2020, 1, 1), date(2020, 1, 1)))
    assert len(s.requests) == 1


def test_circuit_breaker_stops_hammering():
    s = Server(statuses=[503] * 50)
    c = client(s, max_retries=20, breaker=4)
    with pytest.raises(CircuitOpenError):
        c.fetch(build_params(Tile(0, 1, 36, 37), "PRECTOTCORR", date(2020, 1, 1), date(2020, 1, 1)))
    assert len(s.requests) == 4


def test_only_the_power_host_over_https_is_allowed(monkeypatch):
    monkeypatch.setattr(power, "BASE_URL", "https://evil.example.com/api")
    c = client(Server())
    with pytest.raises(ValueError, match="refusing"):
        c.fetch({"a": 1})


def test_resolve_end_and_request_plan_size():
    assert resolve_end("auto", date(2026, 11, 20)) == date(2026, 10, 31)
    cfg = {
        "bbox": KENYA,
        "parameters": ["PRECTOTCORR"],
        "start": "1981-01-01",
        "end": "auto",
        "tile_degrees": 4.5,
    }
    assert len(plan_requests(cfg, date(2026, 11, 20))) == 6 * 46


def test_full_run_then_resume_makes_no_new_requests(tmp_path):
    s = Server()
    cfg = small_cfg()
    st = fetch_all(cfg, client(s), tmp_path, log=lambda *_: None)
    assert st["downloaded"] == 2 and st["failed"] == 0 and len(s.requests) == 2
    assert (tmp_path / "journal.jsonl").read_text().count('"ok"') == 2
    again = fetch_all(cfg, client(s), tmp_path, log=lambda *_: None)
    assert again["skipped"] == 2 and again["downloaded"] == 0 and len(s.requests) == 2


def test_corrupt_and_missing_chunks_are_refetched(tmp_path):
    s = Server()
    cfg = small_cfg()
    fetch_all(cfg, client(s), tmp_path, log=lambda *_: None)
    tile = plan_tiles(0, 2, 36, 38, 4.5)[0]
    p1, p2 = (
        chunk_path(tmp_path, "PRECTOTCORR", tile, date(2020, 1, 1)),
        chunk_path(tmp_path, "PRECTOTCORR", tile, date(2021, 1, 1)),
    )
    p1.write_text("garbage")
    p2.unlink()
    st = fetch_all(cfg, client(s), tmp_path, log=lambda *_: None)
    assert st["downloaded"] == 2 and st["skipped"] == 0


def test_failed_chunk_does_not_stop_the_rest_and_leaves_no_partial_file(tmp_path):
    s = Server(error_for_year=2020)
    st = fetch_all(small_cfg(), client(s), tmp_path, log=lambda *_: None)
    assert st["failed"] == 1 and st["downloaded"] == 1
    assert not list(tmp_path.rglob("*.part")) and len(list(tmp_path.rglob("*.csv"))) == 1
    assert '"failed"' in (tmp_path / "journal.jsonl").read_text()


def test_a_chunk_missing_a_day_is_rejected(tmp_path):
    s = Server(drop_day=date(2020, 6, 1))
    st = fetch_all(small_cfg(end="2020-12-31"), client(s), tmp_path, log=lambda *_: None)
    assert st["failed"] == 1 and not list(tmp_path.rglob("*.csv"))


def test_limit_makes_a_small_trial_run(tmp_path):
    s = Server()
    st = fetch_all(small_cfg(), client(s), tmp_path, log=lambda *_: None, limit=1)
    assert st["downloaded"] == 1 and len(s.requests) == 1


def test_validate_chunk_flags_all_missing_and_bad_location():
    q = {
        "latitude-min": "0",
        "latitude-max": "1",
        "longitude-min": "36",
        "longitude-max": "37",
        "start": "20200101",
        "end": "20200102",
    }
    df = parse_power_csv(csv_for(q))
    assert validate_chunk(df, Tile(0, 1, 36, 37), date(2020, 1, 1), date(2020, 1, 2)) == []
    assert validate_chunk(df, Tile(50, 51, 36, 37), date(2020, 1, 1), date(2020, 1, 2))


def test_compile_drops_duplicate_rows_where_tiles_share_an_edge(tmp_path):
    cfg = small_cfg(
        bbox={"lat_min": 0.0, "lat_max": 9.0, "lon_min": 36.0, "lon_max": 37.0},
        start="2020-01-01",
        end="2020-01-10",
    )
    fetch_all(cfg, client(Server()), tmp_path, log=lambda *_: None)
    assert len(list(tmp_path.rglob("*.csv"))) == 2
    df = compile_table(tmp_path, "PRECTOTCORR")
    assert not df.duplicated(["LAT", "LON", "YEAR", "DOY"]).any()
    assert df["date"].min() == df["date"].min().normalize() and df["LAT"].nunique() == 19


def test_probe_reports_what_the_api_accepts():
    s = Server(max_deg=4.5)
    out = probe_tile_sizes(client(s), KENYA, [4.5, 6.0], date(2020, 1, 1))
    assert out[4.5].startswith("accepted") and out[6.0].startswith("rejected")


def test_network_failure_is_retried_and_reported():
    def boom(request):
        raise httpx.ConnectError("down")

    c = PowerClient(
        delay=0,
        max_retries=2,
        breaker=10,
        transport=httpx.MockTransport(boom),
        sleep=lambda *_: None,
    )
    with pytest.raises(PowerError, match="gave up"):
        c.fetch(build_params(Tile(0, 1, 36, 37), "PRECTOTCORR", date(2020, 1, 1), date(2020, 1, 1)))
