from gm import quota


def test_two_windows_block_until_later_reset_and_never_guess():
    now = 1_900_000_000
    quota.observe({"rateLimitType": "five_hour", "utilization": .979, "resetsAt": now+60}, now)
    assert not quota.block(now)
    quota.observe({"rateLimitType": "five_hour", "utilization": .98, "resetsAt": now+60}, now)
    quota.observe({"rateLimitType": "seven_day", "status": "rejected", "resetsAt": now+600}, now)
    assert quota.block(now)["resume_at"] == now+600
    assert quota.block(now+61)["resume_at"] == now+600
    assert not quota.block(now+601)
    quota.observe({"rateLimitType": "seven_day", "status": "rejected"}, now+602)
    assert quota.block(now+602)["resume_at"] is None


def test_utilization_is_provider_data_not_our_token_ledger():
    now = 1_900_000_000
    quota.observe({"rateLimitType": "seven_day", "utilization": "unknown"}, now)
    assert not quota.block(now)
    quota.observe({"rateLimitType": "seven_day", "utilization": 98, "resetsAt": now+600}, now)
    assert quota.block(now)["resume_at"] == now+600


def test_quota_worker_keeps_guest_and_releases_lease_before_resuming(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from gm import pool

    clock = [1_900_000_000.]
    monkeypatch.setattr(quota, "time", SimpleNamespace(time=lambda: clock[0]))
    cfg = SimpleNamespace(repo=tmp_path, state=tmp_path)
    state, admissions, exits, spawns, notices = {}, [], [], [], []

    class Sched:
        def state_of(self, jid):
            return state.get(jid)
        def submit(self, jid, resources, branch):
            state[jid] = "granted"
            admissions.append(jid)
        def started(self, jid, pid):
            state[jid] = "running"
        def exited(self, jid, ok):
            exits.append((jid, ok))
            state[jid] = "done" if ok else "failed"
            return True
        def snapshot(self):
            return {"paused": False}
        def heartbeat(self, jid, used):
            pass
        def tick(self):
            if quota.scheduled(tmp_path):
                assert exits == [("block/top", False)]
                assert quota.scheduled(tmp_path)[0]["resume_at"] == clock[0] + 60
                clock[0] += 61

    class Guest:
        def __init__(self, cfg, job, task, base):
            self.task, self.artifacts = task, tmp_path
        def is_model_worker(self):
            return True
        def spawn(self):
            spawns.append(self)
            if len(spawns) == 1:
                quota.observe({"rateLimitType": "five_hour", "status": "rejected",
                               "resetsAt": clock[0] + 60})
            return SimpleNamespace(pid=42, poll=lambda: 75 if len(spawns) == 1 else 0)

    monkeypatch.setattr(pool, "Guest", Guest)
    monkeypatch.setattr(pool, "broker_import", lambda *args: ("gm/block/top", "result-sha"))
    monkeypatch.setattr(pool.improve, "observe", lambda *args: None)
    task = SimpleNamespace(id="top", deps=[], command=["gm.worker"], resources={}, artifacts=[])
    assert pool.dispatch(cfg, Sched(), "block", [task], "base", say=notices.append, poll=0)["top"]["ok"]
    assert admissions == ["block/top", "block/top~1"]
    assert spawns[0] is spawns[1]
    assert quota.scheduled(tmp_path) == []


def test_unknown_hold_only_clears_on_fresh_explicit_recovery_of_same_window():
    now = 1_900_000_000
    quota.observe({"rateLimitType": "seven_day", "status": "rejected"}, now)
    allowed = {"rateLimitType": "seven_day", "status": "allowed", "utilization": .02}
    quota.observe(allowed, now+1, request_started_at=now-1)
    assert quota.block(now+1)["resume_at"] is None
    quota.observe({**allowed, "rateLimitType": "five_hour"}, now+2, request_started_at=now+1)
    assert quota.block(now+2)["resume_at"] is None
    quota.observe(allowed, now+3, request_started_at=now+2)
    assert not quota.block(now+3)


def test_known_reset_is_not_cleared_early_by_a_concurrent_event():
    now = 1_900_000_000
    quota.observe({"rateLimitType": "seven_day", "status": "rejected", "resetsAt": now+60}, now)
    quota.observe({"rateLimitType": "seven_day", "status": "allowed", "utilization": .02}, now+3,
                  request_started_at=now+2)
    assert quota.block(now+3)["resume_at"] == now+60
