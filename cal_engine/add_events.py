import sys
import os
from datetime import date, datetime, timedelta

# Add the cal_engine directory to path
sys.path.insert(0, r'd:\cal-engine (1)\cal_engine')

from cal_engine.core.storage import CalendarState, StorageError
from cal_engine.core.operations import add_activity
from cal_engine.core.models import (
    ActivityRule,
    Priority,
    Flexibility,
    Recurrence,
    RecurrenceType,
    TimeConstraints,
    TimeWindow,
)
from cal_engine.core.domain import TimeInterval


def create_activity_rule(
    activity_id: str,
    name: str,
    priority: Priority,
    start_time: str,
    end_time: str,
    target_date: date,
) -> ActivityRule:
    """Create an ActivityRule for a one-time event on target_date."""
    # Calculate end datetime: start_time + duration
    hour, minute = map(int, start_time.split(":"))
    start_dt = datetime.combine(target_date, datetime.min.time().replace(hour=hour, minute=minute))
    
    # Duration based on typical patterns - but we'll use TimeWindow
    # For fixed interval activities
    tw = TimeWindow(start_time=start_time, end_time=end_time)
    time_constraints = TimeConstraints(fixed_interval=tw)
    
    rule = ActivityRule(
        id=activity_id,
        name=name,
        flexibility=Flexibility.FIXED,
        priority=priority,
        recurrence=Recurrence(
            type=RecurrenceType.ONCE,
            days_of_week=[],
            valid_from=target_date.isoformat(),
            valid_until=target_date.isoformat(),
        ),
        time_constraints=time_constraints,
        move_options=None,
    )
    return rule


def main():
    # Target date: 25/12/2026 (Christmas Day)
    target_date = date.fromisoformat("2026-12-25")
    
    # Create activities
    activities = []
    
    # 1. Thi (Exam) - priority CRITICAL, at 13:15 for 90 minutes
    thi_rule = create_activity_rule(
        activity_id="thi",
        name="Thi",
        priority=Priority.CRITICAL,
        start_time="13:15",
        end_time="15:00",  # 13:15 + 90 min = 15:00 (approx)
        target_date=target_date,
    )
    activities.append(thi_rule)
    print(f"Created activity: {thi_rule.name} (id={thi_rule.id}, priority={thi_rule.priority})")
    
    # 2. Toán (Math) - at 13:15 for 90 minutes
    toan_rule = create_activity_rule(
        activity_id="toan",
        name="Toán",
        priority=Priority.NORMAL,
        start_time="13:15",
        end_time="15:00",  # 13:15 + 90 min = 15:00
        target_date=target_date,
    )
    activities.append(toan_rule)
    print(f"Created activity: {toan_rule.name} (id={toan_rule.id}, priority={toan_rule.priority})")
    
    # 3. Tiếng Anh (English) - at 15:15 for 45 minutes
    te_rule = create_activity_rule(
        activity_id="te",
        name="Tiếng Anh",
        priority=Priority.NORMAL,
        start_time="15:15",
        end_time="16:00",  # 15:15 + 45 min = 16:00
        target_date=target_date,
    )
    activities.append(te_rule)
    print(f"Created activity: {te_rule.name} (id={te_rule.id}, priority={te_rule.priority})")
    
    # 4. Hóa học (Chemistry) - on morning of 25/12/2026 at 07:15 for 45 minutes
    hoa_hoc_rule = create_activity_rule(
        activity_id="hoa_hoc",
        name="Hóa học",
        priority=Priority.NORMAL,
        start_time="07:15",
        end_time="08:00",  # 07:15 + 45 min = 08:00
        target_date=target_date,
    )
    activities.append(hoa_hoc_rule)
    print(f"Created activity: {hoa_hoc_rule.name} (id={hoa_hoc_rule.id}, priority={hoa_hoc_rule.priority})")
    
    # Create CalendarState and add activities
    state = CalendarState()
    
    for activity in activities:
        try:
            result = add_activity(state, activity)
            print(f"Added activity: {activity.name}, status: {result.status}")
        except StorageError as e:
            print(f"Error adding {activity.name}: {e}")
    
    # Print summary
    print(f"\nSummary:")
    print(f"Total activities: {len(state.activities)}")
    for act in state.activities:
        tw = act.time_constraints.fixed_interval
        print(f"  - {act.name} (id={act.id}, priority={act.priority}, time={tw.start_time}-{tw.end_time})")
    
    # Save the calendar state
    save_path = r"d:\cal-engine (1)\cal_engine\calendar_events_20261225.json"
    try:
        state.save(save_path)
        print(f"\nCalendar state saved to: {save_path}")
    except StorageError as e:
        print(f"Error saving calendar state: {e}")


if __name__ == "__main__":
    main()