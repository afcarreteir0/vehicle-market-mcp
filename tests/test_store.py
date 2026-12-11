from app import store
from app.store import connect
from tests.conftest import make_listing


def test_an_ad_is_saved_once_and_kept_up_to_date(criteria):
    sid = store.create_search(criteria)
    assert store.save_matches(sid, [make_listing(price=5000)]) == 1
    assert store.save_matches(sid, [make_listing(price=4500)]) == 0
    (match,) = store.get_matches(sid)
    assert match["listing"]["price"] == 4500


def test_same_ad_allowed_in_different_searches(criteria):
    a, b = store.create_search(criteria), store.create_search(criteria)
    assert store.save_matches(a, [make_listing()]) == store.save_matches(b, [make_listing()]) == 1


def test_newest_first(criteria):
    sid = store.create_search(criteria)
    store.save_matches(sid, [make_listing(link="https://olx.pt/2"), make_listing(link="https://olx.pt/1")])
    store.save_matches(sid, [make_listing(link="https://olx.pt/3")])
    assert [m["listing"]["link"][-1] for m in store.get_matches(sid)] == ["3", "2", "1"]


def test_mark_emailed_removes_from_pending_even_if_seen_again(criteria):
    sid = store.create_search(criteria)
    store.save_matches(sid, [make_listing()])
    assert len(store.unemailed(sid, 10)) == 1
    store.mark_emailed(sid, [make_listing().link])
    store.save_matches(sid, [make_listing(price=1)])
    assert store.unemailed(sid, 10) == []


def test_deleting_a_search_deletes_its_ads(criteria):
    sid = store.create_search(criteria)
    store.save_matches(sid, [make_listing()])
    assert store.delete_search(sid) is True
    assert store.get_search(sid) is None and store.get_matches(sid) == []
    assert store.delete_search(sid) is False


def test_interrupted_runs_are_reset_on_startup(criteria):
    sid = store.create_search(criteria)
    store.set_status(sid, "running", "halfway")
    store.init_db()
    assert store.get_search(sid)["status"] == "idle"


def test_results_from_before_scoring_was_removed_are_kept_but_not_emailed(criteria):
    sid = store.create_search(criteria)
    with connect() as db:
        db.execute(
            "CREATE TABLE results (id INTEGER PRIMARY KEY, search_id INTEGER, link TEXT, listing TEXT, deal TEXT, "
            "score INTEGER, qualifies INTEGER, emailed INTEGER, created_at TEXT)"
        )
        db.execute(
            "INSERT INTO results VALUES (1, ?, 'https://olx.pt/old', ?, '{}', 50, 0, 0, '2026-01-01')",
            (sid, make_listing(link="https://olx.pt/old").model_dump_json()),
        )
    store.init_db()
    store.init_db()
    assert [m["listing"]["link"] for m in store.get_matches(sid)] == ["https://olx.pt/old"]
    assert store.unemailed(sid, 10) == []
