from app import store
from tests.conftest import make_deal, make_listing


def test_duplicate_listing_is_stored_only_once(criteria):
    sid = store.create_search(criteria)
    listing = make_listing()
    assert store.save_result(sid, listing, make_deal(), True) is True
    assert store.save_result(sid, listing, make_deal(score=10), True) is False  # same search + link
    assert len(store.get_results(sid, only_qualifying=False)) == 1
    assert store.known_links(sid) == {listing.link}


def test_same_listing_allowed_in_different_searches(criteria):
    a, b = store.create_search(criteria), store.create_search(criteria)
    listing = make_listing()
    assert store.save_result(a, listing, make_deal(), True)
    assert store.save_result(b, listing, make_deal(), True)


def test_results_sorted_by_score_and_filtered_by_qualifies(criteria):
    sid = store.create_search(criteria)
    store.save_result(sid, make_listing(link="https://olx.pt/1"), make_deal(score=75), True)
    store.save_result(sid, make_listing(link="https://olx.pt/2"), make_deal(score=95), True)
    store.save_result(sid, make_listing(link="https://olx.pt/3"), make_deal(score=20, is_good_deal=False), False)
    good = store.get_results(sid)
    assert [r["deal"]["score"] for r in good] == [95, 75]
    assert len(store.get_results(sid, only_qualifying=False)) == 3


def test_mark_emailed_removes_from_pending(criteria):
    sid = store.create_search(criteria)
    listing = make_listing()
    store.save_result(sid, listing, make_deal(), True)
    assert len(store.unemailed_qualifying(sid, 10)) == 1
    store.mark_emailed(sid, [listing.link])
    assert store.unemailed_qualifying(sid, 10) == []


def test_deleting_a_search_deletes_its_results(criteria):
    sid = store.create_search(criteria)
    store.save_result(sid, make_listing(), make_deal(), True)
    assert store.delete_search(sid) is True
    assert store.get_search(sid) is None
    assert store.known_links(sid) == set()
    assert store.delete_search(sid) is False


def test_interrupted_runs_are_reset_on_startup(criteria):
    sid = store.create_search(criteria)
    store.set_status(sid, "running", "halfway")
    store.init_db()
    assert store.get_search(sid)["status"] == "idle"
