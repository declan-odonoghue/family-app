from __future__ import annotations

from datetime import date, timedelta

import pytest

from family_app import auth, db, tasks
from family_app.schedule import Schedule

D = date


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c)
    auth.create_initial_users(
        c, [("alice_example", "correct-horse-battery"), ("bob_example", "staple-paperclip")]
    )
    return c


ALICE, BOB = 1, 2


def new(conn, schedule, today, title="Task", owner=None):
    return tasks.create_task(conn, tasks.TaskInput(title, "", "", owner, schedule), today)


def occs(conn, task_id):
    return conn.execute(
        "SELECT due_start, due_end, status FROM occurrences WHERE task_id = ? ORDER BY id",
        (task_id,),
    ).fetchall()


def titles(items):
    return [i.title for i in items]


LAWN = Schedule("months", months=(3, 5, 9))


def test_month_task_created_in_its_month(conn):
    t = new(conn, LAWN, D(2026, 3, 10), "Fertilise lawn")
    assert [tuple(r) for r in occs(conn, t)] == [("2026-03-01", "2026-03-31", "todo")]
    open_, closed = tasks.month_items(conn, D(2026, 3, 10))
    assert titles(open_) == ["Fertilise lawn"] and closed == []
    assert open_[0].due_label == "Any time in March"


def test_month_task_waits_for_its_month(conn):
    t = new(conn, LAWN, D(2026, 4, 10))
    assert occs(conn, t) == []
    tasks.ensure_all(conn, D(2026, 4, 30))
    assert occs(conn, t) == []
    tasks.ensure_all(conn, D(2026, 5, 1))
    assert [r["due_start"] for r in occs(conn, t)] == ["2026-05-01"]


def test_done_then_next_in_its_month(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 3, 20))
    # Nothing new in March or April; May's appears on 1 May.
    tasks.ensure_all(conn, D(2026, 4, 15))
    assert len(occs(conn, t)) == 1
    tasks.ensure_all(conn, D(2026, 5, 1))
    assert [r["status"] for r in occs(conn, t)] == ["done", "todo"]
    _, closed = tasks.month_items(conn, D(2026, 3, 25))
    assert closed[0].completed_by_name == "alice_example"


def test_unfinished_month_task_is_overdue_then_missed(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    open_, _ = tasks.month_items(conn, D(2026, 4, 10))
    assert open_[0].overdue
    tasks.ensure_all(conn, D(2026, 5, 1))
    assert [r["status"] for r in occs(conn, t)] == ["missed", "todo"]
    open_, _ = tasks.month_items(conn, D(2026, 5, 1))
    assert len(open_) == 1 and not open_[0].overdue


def test_floating_interval_is_never_missed(conn):
    bathroom = Schedule("interval", every=1, unit="month", start=D(2026, 5, 1))
    t = new(conn, bathroom, D(2026, 5, 1))
    tasks.ensure_all(conn, D(2026, 8, 1))
    assert [r["status"] for r in occs(conn, t)] == ["todo"]
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", BOB, D(2026, 8, 3))
    tasks.ensure_all(conn, D(2026, 9, 1))
    assert [tuple(r) for r in occs(conn, t)][-1] == ("2026-09-03", "2026-09-03", "todo")


def test_short_interval_creates_next_straight_away(conn):
    plants = Schedule("interval", every=3, unit="day", start=D(2026, 5, 1))
    t = new(conn, plants, D(2026, 5, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 5, 2))
    assert [tuple(r) for r in occs(conn, t)][-1] == ("2026-05-05", "2026-05-05", "todo")


def test_next_month_interval_not_created_early(conn):
    bathroom = Schedule("interval", every=1, unit="month", start=D(2026, 5, 20))
    t = new(conn, bathroom, D(2026, 5, 20))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 5, 20))
    assert len(occs(conn, t)) == 1  # 20 June is next month
    tasks.ensure_all(conn, D(2026, 6, 1))
    assert len(occs(conn, t)) == 2


def test_fixed_interval_misses_and_moves_on(conn):
    s = Schedule("interval", every=2, unit="week", fixed=True, start=D(2026, 5, 1))
    t = new(conn, s, D(2026, 5, 1))
    tasks.ensure_all(conn, D(2026, 5, 16))  # 15 May has started
    assert [tuple(r) for r in occs(conn, t)] == [
        ("2026-05-01", "2026-05-01", "missed"),
        ("2026-05-15", "2026-05-15", "todo"),
    ]


def test_one_open_item_per_task_whatever_happens(conn):
    s = Schedule("interval", every=1, unit="week", fixed=True, start=D(2026, 1, 1))
    t = new(conn, s, D(2026, 1, 1))
    for offset in range(0, 200, 3):
        tasks.ensure_all(conn, D(2026, 1, 1) + timedelta(days=offset))
        n_open = conn.execute(
            "SELECT COUNT(*) FROM occurrences "
            "WHERE task_id = ? AND status IN ('todo', 'in_progress')",
            (t,),
        ).fetchone()[0]
        assert n_open == 1


def test_start_picks_up_an_either_task(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    open_, _ = tasks.month_items(conn, D(2026, 3, 1))
    assert open_[0].owner_id is None
    tasks.apply_action(conn, open_[0].id, "start", BOB, D(2026, 3, 2))
    open_, _ = tasks.month_items(conn, D(2026, 3, 2))
    assert open_[0].status == "in_progress" and open_[0].owner_name == "bob_example"
    assert t


def test_owner_filter_includes_either(conn):
    new(conn, LAWN, D(2026, 3, 1), "Either task")
    new(conn, LAWN, D(2026, 3, 1), "Alice task", owner=ALICE)
    new(conn, LAWN, D(2026, 3, 1), "Bob task", owner=BOB)
    open_, _ = tasks.month_items(conn, D(2026, 3, 1), owner_id=ALICE)
    assert sorted(titles(open_)) == ["Alice task", "Either task"]


def test_skip_counts_for_floating(conn):
    s = Schedule("interval", every=2, unit="week", start=D(2026, 5, 1))
    t = new(conn, s, D(2026, 5, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "skip", ALICE, D(2026, 5, 4))
    assert [tuple(r) for r in occs(conn, t)] == [
        ("2026-05-01", "2026-05-01", "skipped"),
        ("2026-05-18", "2026-05-18", "todo"),
    ]


def test_reopen_removes_untouched_follow_up(conn):
    s = Schedule("interval", every=3, unit="day", start=D(2026, 5, 1))
    t = new(conn, s, D(2026, 5, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 5, 1))
    tasks.apply_action(conn, occ_id, "reopen", ALICE, D(2026, 5, 1))
    assert [r["status"] for r in occs(conn, t)] == ["todo"]


def test_reopen_refused_when_newer_one_started(conn):
    s = Schedule("interval", every=3, unit="day", start=D(2026, 5, 1))
    t = new(conn, s, D(2026, 5, 1))
    (first,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, first, "done", ALICE, D(2026, 5, 1))
    second = conn.execute("SELECT MAX(id) FROM occurrences WHERE task_id = ?", (t,)).fetchone()[0]
    tasks.apply_action(conn, second, "start", BOB, D(2026, 5, 2))
    with pytest.raises(tasks.ActionError):
        tasks.apply_action(conn, first, "reopen", ALICE, D(2026, 5, 2))
    assert [r["status"] for r in occs(conn, t)] == ["done", "in_progress"]


def test_invalid_transitions(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    with pytest.raises(tasks.ActionError):
        tasks.apply_action(conn, occ_id, "reopen", ALICE, D(2026, 3, 1))
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 3, 1))
    with pytest.raises(tasks.ActionError):
        tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 3, 1))
    with pytest.raises(tasks.ActionError):
        tasks.apply_action(conn, 9999, "done", ALICE, D(2026, 3, 1))


def test_once_task(conn):
    t = new(conn, Schedule("once"), D(2026, 5, 1), "Fix the gate")
    open_, _ = tasks.month_items(conn, D(2026, 5, 1))
    assert open_[0].due_label == "No date"
    tasks.apply_action(conn, open_[0].id, "done", ALICE, D(2026, 5, 2))
    tasks.ensure_all(conn, D(2027, 1, 1))
    assert len(occs(conn, t)) == 1


def test_once_task_due_later(conn):
    t = new(conn, Schedule("once", start=D(2026, 7, 1)), D(2026, 5, 1))
    assert occs(conn, t) == []
    tasks.ensure_all(conn, D(2026, 7, 1))
    assert len(occs(conn, t)) == 1


def test_schedule_change_replaces_untouched_todo_only(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    data = tasks.TaskInput("Task", "", "", None, Schedule("months", months=(4, 6)))
    tasks.update_task(conn, t, data, D(2026, 3, 5))
    assert occs(conn, t) == []  # March item dropped; April comes on 1 April
    tasks.ensure_all(conn, D(2026, 4, 1))
    assert [r["due_start"] for r in occs(conn, t)] == ["2026-04-01"]


def test_schedule_change_keeps_in_progress_and_history(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "start", ALICE, D(2026, 3, 2))
    tasks.update_task(
        conn,
        t,
        tasks.TaskInput("Task", "", "", None, Schedule("months", months=(3, 6))),
        D(2026, 3, 5),
    )
    assert [r["status"] for r in occs(conn, t)] == ["in_progress"]


def test_schedule_change_does_not_repeat_done_month(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 3, 2))
    tasks.update_task(
        conn,
        t,
        tasks.TaskInput("Task", "", "", None, Schedule("months", months=(3, 4))),
        D(2026, 3, 5),
    )
    tasks.ensure_all(conn, D(2026, 3, 30))
    assert [r["status"] for r in occs(conn, t)] == ["done"]
    tasks.ensure_all(conn, D(2026, 4, 1))
    assert [r["due_start"] for r in occs(conn, t)] == ["2026-03-01", "2026-04-01"]


def test_editing_title_keeps_interval_item(conn):
    s = Schedule("interval", every=1, unit="month", start=D(2026, 5, 10))
    t = new(conn, s, D(2026, 5, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 5, 3))
    tasks.ensure_all(conn, D(2026, 6, 1))
    task = tasks.get_task(conn, t)
    nd = tasks.next_due(conn, task)
    assert nd == D(2026, 6, 3)
    same = Schedule("interval", every=1, unit="month", start=nd)
    before = occs(conn, t)
    tasks.update_task(conn, t, tasks.TaskInput("Renamed", "", "", None, same), D(2026, 6, 2))
    assert [tuple(r) for r in occs(conn, t)] == [tuple(r) for r in before]


def test_changing_default_owner_moves_untouched_item(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    tasks.update_task(conn, t, tasks.TaskInput("Task", "", "", BOB, LAWN), D(2026, 3, 2))
    open_, _ = tasks.month_items(conn, D(2026, 3, 2))
    assert open_[0].owner_id == BOB


def test_archive_restore_delete(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    tasks.archive_task(conn, t)
    assert tasks.month_items(conn, D(2026, 3, 1)) == ([], [])
    assert [r["id"] for r in tasks.list_tasks(conn, archived=True)] == [t]
    tasks.ensure_all(conn, D(2026, 5, 1))
    assert occs(conn, t) == []
    tasks.restore_task(conn, t, D(2026, 5, 2))
    assert [r["due_start"] for r in occs(conn, t)] == ["2026-05-01"]
    tasks.delete_task(conn, t)
    assert tasks.get_task(conn, t) is None
    assert conn.execute("SELECT COUNT(*) FROM occurrences").fetchone()[0] == 0


def test_list_tasks_shows_last_done(conn):
    t = new(conn, LAWN, D(2026, 3, 1), "Lawn")
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", BOB, D(2026, 3, 12))
    (row,) = tasks.list_tasks(conn)
    assert row["last_done_on"] == "2026-03-12" and row["last_done_by"] == "bob_example"


def test_transaction_rolls_back(conn):
    t = new(conn, LAWN, D(2026, 3, 1))
    with pytest.raises(RuntimeError), db.transaction(conn):
        tasks.delete_task(conn, t)
        raise RuntimeError
    assert tasks.get_task(conn, t) is not None


def test_next_due_after_done_in_a_later_month_and_editing_it(conn):
    bathroom = Schedule("interval", every=1, unit="month", start=D(2026, 11, 20))
    t = new(conn, bathroom, D(2026, 11, 1))
    (occ_id,) = conn.execute("SELECT id FROM occurrences WHERE task_id = ?", (t,)).fetchone()
    tasks.apply_action(conn, occ_id, "done", ALICE, D(2026, 11, 29))
    # Next one (29 Dec) is not created yet, but the edit form must show it.
    assert tasks.next_due(conn, tasks.get_task(conn, t)) == D(2026, 12, 29)

    # Saving the form unchanged keeps 29 Dec.
    same = Schedule("interval", every=1, unit="month", start=D(2026, 12, 29))
    tasks.update_task(conn, t, tasks.TaskInput("Task", "", "", None, same), D(2026, 11, 30))
    tasks.ensure_all(conn, D(2026, 12, 1))
    assert occs(conn, t)[-1]["due_start"] == "2026-12-29"

    # Moving it by hand to 15 Dec sticks, even though the item is created later.
    conn.execute("DELETE FROM occurrences WHERE task_id = ? AND status = 'todo'", (t,))
    moved = Schedule("interval", every=1, unit="month", start=D(2027, 1, 15))
    tasks.update_task(conn, t, tasks.TaskInput("Task", "", "", None, moved), D(2026, 12, 2))
    assert tasks.next_due(conn, tasks.get_task(conn, t)) == D(2027, 1, 15)
    tasks.ensure_all(conn, D(2027, 1, 1))
    assert occs(conn, t)[-1]["due_start"] == "2027-01-15"
