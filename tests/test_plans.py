"""Reservation and distribution tests. The clock and Chrome transport stay local."""

import json
import threading
from contextlib import nullcontext
from pathlib import Path

import browser
import planner
import pytest
import receipts
import storage
from queue_store import Desk, StudioError, uid
from server import preflight
from test_web import upload


@pytest.fixture
def clock(monkeypatch):
    t = [1_800_000_000]
    monkeypatch.setattr(planner, "now", lambda: t[0])
    monkeypatch.setattr(browser, "REVIEW_DELAYS", ())
    monkeypatch.setattr(browser, "chrome", lambda path: nullcontext(path.name))

    def unexpected(*args):
        raise AssertionError("No browser operation expected")

    monkeypatch.setattr(browser, "publish", unexpected)
    return t


@pytest.fixture
def desk(tmp_path, clock):
    d = Desk(tmp_path, lambda _: None)
    d.accounts = [
        {
            "id": uid(),
            "handle": "cloud",
            "audiences": ["everyone", "friends", "only_you"],
        },
        {
            "id": uid(),
            "handle": "rain",
            "audiences": ["followers", "friends", "only_you"],
        },
    ]
    upload(d)
    return d


def distribute(d, audience="only_you"):
    d.dispatch(
        {
            "op": "distribute",
            "ids": [j["id"] for j in d.jobs],
            "targets": [
                {"account": a["id"], "visibility": audience} for a in d.accounts
            ],
        }
    )


def time_rows(d, start, interval):
    d.dispatch(
        {
            "op": "assign",
            "ids": [j["id"] for j in d.jobs],
            "rows": [{"publishAt": start, "interval": interval} for j in d.jobs],
        }
    )


def publish(d, items=None):
    items = items or d.jobs
    d.dispatch(
        {
            "op": "publish",
            "ids": [j["id"] for j in items],
            "review": [d.manifest(j) for j in items],
            "autoConfirm": False,
        }
    )


def joined(d):
    d.worker.join(5)
    assert not d.worker.is_alive()
    assert not d.busy


def test_clones_are_independent_share_one_file_and_do_not_repeat(desk):
    d = desk
    upload(d, "train.mp4", "train")
    distribute(d)
    assert len(d.jobs) == 4
    one, two, three, four = d.jobs
    assert one["path"] == two["path"] and three["path"] == four["path"]
    assert len({j["id"] for j in d.jobs}) == 4
    assert len(list(d.media.iterdir())) == 2
    d.dispatch(
        {
            "op": "edit",
            "ids": [two["id"]],
            "changes": {"caption": "custom", "visibility": "followers"},
        }
    )
    assert one["caption"] != two["caption"] and one["visibility"] == "only_you"
    with pytest.raises(StudioError, match="已有相同视频"):
        d.dispatch(
            {
                "op": "distribute",
                "ids": [one["id"]],
                "targets": [{"account": two["account"]}],
            }
        )
    d.dispatch({"op": "remove", "ids": [one["id"]]})
    storage.sweep(d)
    assert Path(two["path"]).exists()
    d.dispatch({"op": "remove", "ids": [two["id"]]})
    assert not Path(two["path"]).exists() and Path(three["path"]).exists()


def test_distribution_atomic_on_incompatible_target(desk):
    d = desk
    before = json.dumps(d.jobs)
    with pytest.raises(StudioError, match="可见范围"):
        distribute(d, "everyone")
    assert json.dumps(d.jobs) == before
    bad = [{"account": d.accounts[0]["id"]}] * 2
    with pytest.raises(StudioError):
        d.dispatch({"op": "distribute", "ids": [d.jobs[0]["id"]], "targets": bad})
    assert json.dumps(d.jobs) == before


def test_changing_accounts_never_broadens_scope(desk):
    d = desk
    j = d.jobs[0]
    j.update(account=d.accounts[0]["id"], visibility="everyone")
    d.dispatch(
        {"op": "assign", "ids": [j["id"]], "rows": [{"account": d.accounts[1]["id"]}]}
    )
    assert j["visibility"] == ""
    with pytest.raises(StudioError):
        d.dispatch(
            {"op": "edit", "ids": [j["id"]], "changes": {"visibility": "everyone"}}
        )
    j["visibility"] = "followers"
    d.set_audiences(d.accounts[1], ["friends", "only_you"], "studio")
    assert not j["visibility"]
    assert receipts.visible_class(["Followers"]) == "followers"
    assert receipts.broader("followers", "friends")
    assert receipts.broader("everyone", "followers")
    assert not receipts.broader("friends", "followers")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("interval", -1),
        ("interval", 1.5),
        ("interval", 604801),
        ("publishAt", True),
        ("publishAt", "1800001000"),
        ("publishAt", 1800000000),
        ("publishAt", -1),
    ],
)
def test_invalid_timing_changes_nothing(desk, key, value):
    d = desk
    distribute(d)
    with pytest.raises(StudioError):
        d.dispatch(
            {
                "op": "assign",
                "ids": [j["id"] for j in d.jobs],
                "rows": [{"interval": 10}, {key: value}],
            }
        )
    assert not any("interval" in j for j in d.jobs)


def test_edited_timing_invalidates_review_and_expired_preflight(desk, clock):
    d = desk
    distribute(d)
    time_rows(d, clock[0] + 4, 60)
    review = [d.manifest(j) for j in d.jobs]
    ids = [j["id"] for j in d.jobs]
    time_rows(d, clock[0] + 4, 90)
    with pytest.raises(StudioError, match="任务发生变化"):
        d.dispatch({"op": "publish", "ids": ids, "review": review})
    clock[0] += 5
    assert len(preflight(d, ids)["issues"]) == 2
    with pytest.raises(StudioError, match="计划时间已过"):
        publish(d)
    assert not d.worker


def test_cancel_and_duplicate_reservation(desk, clock):
    d = desk
    distribute(d)
    time_rows(d, clock[0] + 60, 10)
    publish(d, d.jobs[:1])
    j = d.jobs[0]
    plan = d.snapshot()["jobs"][0]
    assert plan["dueAt"] == clock[0] + 60 and plan["status"] == "scheduled"
    assert not {"hash", "path", "schedule", "storageKey"}.intersection(plan)
    with pytest.raises(StudioError, match="定时任务"):
        d.dispatch({"op": "forget", "id": j["account"]})
    with pytest.raises(StudioError):
        d.dispatch({"op": "remove", "ids": [j["id"]]})
    d.jobs[1]["account"] = j["account"]
    with pytest.raises(StudioError, match="相同视频"):
        publish(d, d.jobs[1:])
    d.dispatch({"op": "cancelPlan", "planId": plan["planId"]})
    assert j["status"] == "draft" and not j.get("publishAt") and not j.get("interval")
    clock[0] += 90
    assert not d.tick() and not d.worker


def test_no_clients_restart_and_gap_from_completion(desk, clock, monkeypatch):
    d = desk
    distribute(d)
    due = clock[0] + 20
    time_rows(d, due, 60)
    result = []

    def send(owner, j, step, check, commit):
        assert owner == j["account"] and not step.auto_confirm
        assert Path(j["path"]).is_file()
        commit()
        result.append((owner, clock[0]))
        clock[0] += 17
        return {
            "postId": str(7222222222222222222 + len(result)),
            "postStatus": "only_you",
        }

    monkeypatch.setattr(browser, "publish", send)
    publish(d)
    assert not d.busy and not d.worker
    d = Desk(d.home, lambda _: None)
    clock[0] = due - 0.01
    assert not d.tick()
    clock[0] = due
    threads = [threading.Thread(target=d.tick) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    joined(d)
    assert [j["status"] for j in d.jobs] == ["submitted", "scheduled"]
    assert Path(d.jobs[0]["path"]).exists()
    d = Desk(d.home, lambda _: None)
    assert d.snapshot()["jobs"][1]["dueAt"] == due + 17 + 60
    clock[0] += 59
    assert not d.tick()
    clock[0] += 1
    assert d.tick()
    joined(d)
    assert result == [(d.accounts[0]["id"], due), (d.accounts[1]["id"], due + 77)]
    assert all(
        j["status"] == "submitted" and not Path(j["path"]).exists() for j in d.jobs
    )
    assert not d.tick() and not Desk(d.home, lambda _: None).tick()


@pytest.mark.parametrize(
    "change", ["clock", "restart", "account", "caption", "hash", "scope", "interrupted"]
)
def test_unsafe_launch_is_cancelled(desk, clock, change):
    d = desk
    distribute(d)
    time_rows(d, clock[0] + 5, 60)
    publish(d)
    clock[0] += 5
    if change in ("clock", "restart"):
        clock[0] += planner.GRACE + 1
        if change == "restart":
            d = Desk(d.home, lambda _: None)
    elif change == "account":
        d.accounts[0]["handle"] = "other"
    elif change == "caption":
        d.jobs[0]["caption"] = "different"
    elif change == "hash":
        d.jobs[0]["hash"] = "not reviewed"
    elif change == "scope":
        d.accounts[0]["audiences"] = ["friends"]
    else:
        d.jobs[0]["status"] = "committed"
        d.persist()
        d = Desk(d.home, lambda _: None)
    d.tick()
    assert not d.worker
    assert d.jobs[0]["status"] == ("uncertain" if change == "interrupted" else "draft")
    assert d.jobs[1]["status"] == "draft"
    assert all("schedule" not in j for j in d.jobs)


@pytest.mark.parametrize("mode", ["unclear", "toast", "stopped", "wrong", "review"])
def test_incomplete_receipt_stops_future_posts(desk, clock, monkeypatch, mode):
    d = desk
    distribute(d)
    time_rows(d, 0, 60)
    attempts = []

    def attempt(profile, j, step, check, commit):
        attempts.append(j["id"])
        if mode == "stopped":
            d.dispatch({"op": "stop"})
        commit()
        if mode == "unclear":
            raise TimeoutError()
        if mode == "toast":
            return "accepted"
        return {
            "postId": "7333333333333333333",
            "postStatus": "review" if mode == "review" else "everyone",
        }

    monkeypatch.setattr(browser, "publish", attempt)
    publish(d)
    joined(d)
    clock[0] += 500
    assert d.jobs[1]["status"] == "draft"
    assert d.jobs[0]["status"] == {"unclear": "uncertain", "stopped": "draft"}.get(
        mode, "submitted"
    )
    assert not d.tick() and attempts == [d.jobs[0]["id"]]
    assert Path(d.jobs[1]["path"]).is_file()


def test_accepted_review_persisted_before_follow_up(desk, clock, monkeypatch):
    d = desk
    distribute(d)
    time_rows(d, 0, 60)
    attempts = []
    vid = "7655555555555555555"

    def attempt(profile, j, step, check, commit):
        attempts.append(j["id"])
        commit()
        step.accepted("submitted")
        return {"postId": vid, "postStatus": "review"}

    def verify(ctx, j, step, check):
        saved = json.loads(d.db.read_text())["jobs"][0]
        assert saved["status"] == "submitted" and saved["postId"] == vid
        assert saved["postStatus"] == "review"
        clock[0] += 36
        return {"postId": vid, "postStatus": "only_you"}

    monkeypatch.setattr(browser, "publish", attempt)
    monkeypatch.setattr(browser, "follow_review", verify)
    publish(d)
    joined(d)
    assert attempts == [d.jobs[0]["id"]]
    assert d.jobs[0]["postStatus"] == "only_you"
    assert d.jobs[1]["schedule"]["due"] == clock[0] + 60


def test_review_uses_only_the_confirmed_id(monkeypatch):
    vid = "7655555555555555555"
    job = {"postId": vid, "postStatus": "review", "handle": "cloud"}
    reads = []
    monkeypatch.setattr(browser, "REVIEW_DELAYS", (0, 0))
    monkeypatch.setattr(browser, "confirm_owner", lambda *args: None)

    def snapshot(ctx, handle, check, seconds, post_id):
        reads.append((handle, post_id))
        if len(reads) == 1:
            return receipts.Snapshot(1, {"7999999999999999999": {"status": "everyone"}})
        return receipts.Snapshot(1, {vid: {"status": "only_you"}})

    monkeypatch.setattr(browser, "studio_snapshot", snapshot)
    result = browser.follow_review(None, job, lambda _: None, lambda: None)
    assert result == {"postId": vid, "postStatus": "only_you"}
    assert reads == [("cloud", vid)] * 2
