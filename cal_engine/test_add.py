from cal_engine.core.domain import (
    AtEvent,
    DueEvent,
    FixedActivity,
    Priority,
    TimeInterval,
)


def test_canonical_domain_objects_construct():
    fixed = FixedActivity(
        id="test1",
        name="Test",
        start_time="13:15",
        end_time="15:00",
        date="2026-12-25",
    )
    interval = TimeInterval(start_time="13:15", end_time="15:00")
    due = DueEvent(
        id="test2",
        name="Test Due",
        start_date="2026-12-25",
        due_date="2026-12-25",
    )
    at = AtEvent(
        id="test3",
        name="Test At",
        datetime="2026-12-25T13:15:00",
    )

    assert fixed.priority == Priority.NORMAL
    assert interval.start_time == "13:15"
    assert due.due_date == "2026-12-25"
    assert at.datetime == "2026-12-25T13:15:00"