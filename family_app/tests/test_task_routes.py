from __future__ import annotations

import re
from datetime import date

import pytest

from .conftest import ALICE, csrf_from, do_login

TODAY = date(2026, 3, 10)


@pytest.fixture
def c(app, set_up_client):
    app.state.today = lambda: TODAY
    assert do_login(set_up_client, *ALICE).status_code == 303
    return set_up_client


def add_task(c, **fields):
    page = c.get("task-new")
    data = {"csrf": csrf_from(page.text), "title": "Task", "owner": "", **fields}
    return c.post("task-new", data=data, follow_redirects=False)


def item_ids(html: str) -> list[str]:
    return re.findall(
        r'name="id" value="(\d+)">\s*<input type="hidden" name="action" value="owner"', html
    )


def act(c, occurrence_id, action, back="month", **extra):
    page = c.get("month")
    return c.post(
        "item",
        data={
            "csrf": csrf_from(page.text),
            "id": occurrence_id,
            "action": action,
            "back": back,
            **extra,
        },
        follow_redirects=False,
    )


def test_pages_need_login(app, set_up_client):
    for path in ("/", "month", "tasks", "task-new", "task-edit?id=1"):
        r = set_up_client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "login", path


def test_empty_month_invites_first_task(c):
    page = c.get("month")
    assert "March 2026" in page.text and "No tasks yet" in page.text


def test_add_month_task_shows_this_month(c):
    r = add_task(c, title="Fertilise lawn", kind="months", months=["3", "5", "9"], area="Garden")
    assert r.status_code == 303 and r.headers["location"] == "tasks"
    tasks_page = c.get("tasks").text
    assert "Fertilise lawn" in tasks_page and "In Mar, May, Sep" in tasks_page
    assert "Added “Fertilise lawn”." in tasks_page  # flash message
    month = c.get("month").text
    assert "Fertilise lawn" in month and "Any time in March" in month and "Garden" in month


def test_done_moves_item_to_done_and_undo(c):
    add_task(
        c, title="Clean bathrooms", kind="interval", every="1", unit="month", start="2026-03-05"
    )
    month = c.get("month").text
    assert "Overdue" in month
    (occ,) = item_ids(month)
    assert act(c, occ, "done").headers["location"] == "month"
    month = c.get("month").text
    assert "Done this month" in month and "by alice_example" in month and "Overdue" not in month
    act(c, occ, "reopen")
    assert "Done this month" not in c.get("month").text


def test_start_and_change_owner(c):
    add_task(c, title="Service boiler", kind="dates", dates="12 Mar")
    (occ,) = item_ids(c.get("month").text)
    act(c, occ, "start")
    month = c.get("month").text
    assert "In progress" in month
    assert re.search(r'<option value="1" selected>alice_example', month)
    act(c, occ, "owner", owner="2")
    assert re.search(r'<option value="2" selected>bob_example', c.get("month").text)


def test_owner_filter(c):
    add_task(c, title="Alice job", kind="once", owner="1")
    add_task(c, title="Bob job", kind="once", owner="2")
    mine = c.get("month?owner=me").text
    assert "<strong>Alice job</strong>" in mine and "<strong>Bob job</strong>" not in mine
    theirs = c.get("month?owner=partner").text
    assert "<strong>Bob job</strong>" in theirs and "<strong>Alice job</strong>" not in theirs


def test_invalid_action_shows_message(c):
    add_task(c, title="Fix gate", kind="once")
    (occ,) = item_ids(c.get("month").text)
    act(c, occ, "done")
    act(c, occ, "done")
    assert "not possible any more" in c.get("month").text


def test_back_is_restricted_to_known_relative_targets(c):
    add_task(c, title="Fix gate", kind="once")
    (occ,) = item_ids(c.get("month").text)
    r = act(c, occ, "start", back="https://evil.example/")
    assert r.headers["location"] == "month"
    r = act(c, occ, "done", back="month?owner=me")
    assert r.headers["location"] == "month?owner=me"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"title": "", "kind": "once"}, "Give the task a title."),
        ({"kind": "months"}, "pick at least one month"),
        ({"kind": "dates", "dates": "31 Feb"}, "can&#39;t read the date"),
        ({"kind": "interval", "every": "0", "start": "2026-03-01"}, "from 1 to 365"),
        ({"kind": "interval", "every": "2", "start": ""}, "next due"),
        ({"kind": "weekly"}, "how often"),
        ({"kind": "once", "owner": "99"}, "Pick an owner"),
    ],
)
def test_form_validation_keeps_values(c, fields, message):
    r = add_task(c, notes="keep me", **fields)
    assert r.status_code == 400
    assert message in r.text
    assert "keep me" in r.text


def test_edit_prefills_and_saves(c):
    add_task(
        c, title="Clean bathrooms", kind="interval", every="1", unit="month", start="2026-03-20"
    )
    task_id = re.search(r"task-edit\?id=(\d+)", c.get("tasks").text).group(1)
    form = c.get(f"task-edit?id={task_id}").text
    assert 'value="Clean bathrooms"' in form and 'value="2026-03-20"' in form
    r = c.post(
        "task-edit",
        data={
            "csrf": csrf_from(form),
            "id": task_id,
            "title": "Clean both bathrooms",
            "kind": "interval",
            "every": "2",
            "unit": "week",
            "start": "2026-03-20",
            "owner": "2",
        },
        follow_redirects=False,
    )
    assert r.headers["location"] == "tasks"
    page = c.get("tasks").text
    assert "Clean both bathrooms" in page and "Every 2 weeks" in page and "bob_example" in page


def test_archive_restore_delete(c):
    add_task(c, title="Paint fence", kind="once")
    task_id = re.search(r"task-edit\?id=(\d+)", c.get("tasks").text).group(1)
    csrf = csrf_from(c.get("tasks").text)
    c.post("task-archive", data={"csrf": csrf, "id": task_id})
    assert "Archived (1)" in c.get("tasks").text
    assert "Paint fence" not in c.get("month").text
    c.post("task-restore", data={"csrf": csrf, "id": task_id})
    assert "Paint fence" in c.get("month").text
    c.post("task-archive", data={"csrf": csrf, "id": task_id})
    r = c.post("task-delete", data={"csrf": csrf, "id": task_id}, follow_redirects=False)
    assert r.headers["location"] == "tasks"
    page = c.get("tasks").text
    assert "Deleted “Paint fence” and its history." in page and "Archived" not in page


def test_missing_task_is_handled(c):
    r = c.get("task-edit?id=999", follow_redirects=False)
    assert r.headers["location"] == "tasks"
    csrf = csrf_from(c.get("tasks").text)
    r = c.post("task-delete", data={"csrf": csrf, "id": "999"}, follow_redirects=False)
    assert r.headers["location"] == "tasks"


def test_task_post_needs_csrf(c):
    r = c.post("task-new", data={"title": "x", "kind": "once"})
    assert r.status_code == 400


def test_no_absolute_links_on_task_pages(c):
    add_task(c, title="Paint fence", kind="once")
    for path in ("/", "month", "tasks", "task-new"):
        html = c.get(path).text
        assert not re.search(r'(href|action|src)="/', html), path


def test_new_task_defaults_to_just_once(c):
    form = c.get("task-new").text
    assert re.search(r'value="once" checked', form)
    assert not re.search(r'value="interval" checked', form)


def test_month_separates_just_once_from_repeating(c):
    add_task(c, title="Fix gate", kind="once")
    add_task(c, title="Fertilise lawn", kind="months", months=["3"])
    month = c.get("month").text
    repeating, once = month.index(">Repeating <"), month.index(">Just once <")
    lawn, gate = month.index("<strong>Fertilise lawn<"), month.index("<strong>Fix gate<")
    assert repeating < lawn < once < gate


def test_month_tiles_are_compact(c):
    add_task(c, title="Fix gate", kind="once", owner="2", notes="Hinge is loose")
    add_task(c, title="Sweep", kind="once")
    month = c.get("month").text
    # Notes sit inside the collapsed details; the owner shows as a tint, not as text.
    assert re.search(
        r"<details class=\"task-main\">(?:(?!</details>).)*Hinge is loose", month, re.S
    )
    assert 'class="item task-item owner-2 ' in month and 'class="item task-item owner-0 ' in month
    assert "Either of us" not in month and "Either of us" not in c.get("tasks").text
    assert '<option value="" selected></option>' in month
    for label in ("Start", "Done", "Skip", "Delete task"):
        assert f'aria-label="{label}"' in month


def test_delete_from_month_returns_to_month(c):
    add_task(c, title="Fix gate", kind="once")
    month = c.get("month?owner=me").text
    task_id = re.search(
        r'action="task-delete"[^>]*>\s*<input[^>]*>\s*<input[^>]*value="(\d+)"', month
    )
    r = c.post(
        "task-delete",
        data={"csrf": csrf_from(month), "id": task_id.group(1), "back": "month?owner=me"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "month?owner=me"
    month = c.get("month").text
    assert "Deleted “Fix gate”" in month and "<strong>Fix gate</strong>" not in month
