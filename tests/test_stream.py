import duckdb

from foodrisk.stream.consumer import process_batch
from foodrisk.stream.queue import FileQueue
from foodrisk.stream.simulate import simulate_price_reports

M, K = ["Mombasa", "Nairobi"], ["Maize", "Beans"]


def test_simulation_is_deterministic_labelled_and_unique():
    a = simulate_price_reports(M, K, 50, seed=1)
    b = simulate_price_reports(M, K, 50, seed=1)
    assert a == b
    assert {e["source"] for e in a} == {"SIMULATED"}
    assert len({e["event_id"] for e in a}) == 50


def test_queue_offset_moves_only_on_commit(tmp_path):
    q = FileQueue(tmp_path, "t")
    q.publish([{"a": 1}, {"a": 2}, {"a": 3}])
    ev, off = q.poll(2)
    assert len(ev) == 2 and off == 2
    ev2, _ = q.poll(2)
    assert len(ev2) == 2  # nothing committed, so the same two come again
    q.commit(off)
    ev3, off3 = q.poll(10)
    assert ev3 == [{"a": 3}] and off3 == 3


def test_consumer_loads_good_quarantines_bad_and_is_idempotent(tmp_path):
    q = FileQueue(tmp_path, "p")
    events = simulate_price_reports(M, K, 100, seed=2, bad_share=0.1)
    q.publish(events)
    con = duckdb.connect(":memory:")
    r = process_batch(con, q)
    n_loaded = con.execute("SELECT count(*) FROM stream_price_events").fetchone()[0]
    n_q = con.execute("SELECT count(*) FROM ops_quarantine").fetchone()[0]
    assert r["read"] == 100 and r["loaded"] == n_loaded and r["quarantined"] == n_q
    assert n_loaded + n_q == 100 and n_q > 0
    # redelivery: the same events published again are skipped by event_id
    q.publish(events)
    r2 = process_batch(con, q)
    assert r2["loaded"] == 0 and r2["duplicates"] == n_loaded
    assert con.execute("SELECT count(*) FROM stream_price_events").fetchone()[0] == n_loaded


def test_crash_before_commit_means_redelivery_not_loss(tmp_path):
    q = FileQueue(tmp_path, "c")
    q.publish(simulate_price_reports(M, K, 10, seed=3))
    ev, _ = q.poll()  # consumer "crashes" here: no commit
    assert len(ev) == 10
    con = duckdb.connect(":memory:")
    assert process_batch(con, q)["loaded"] == 10


def test_corrupt_line_is_quarantined_not_fatal(tmp_path):
    q = FileQueue(tmp_path, "x")
    q.publish(simulate_price_reports(M, K, 3, seed=4))
    with q.log.open("a") as f:
        f.write("{not json\n")
    con = duckdb.connect(":memory:")
    r = process_batch(con, q)
    assert r["loaded"] == 3 and r["quarantined"] == 1
