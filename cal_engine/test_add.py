import sys
sys.path.insert(0, r'd:\cal-engine (1)\cal_engine')
from cal_engine.core.domain import FixedActivity, Priority, Importance, TimeInterval

# Check FixedActivity fields
fa = FixedActivity(id='test1', name='Test')
print('FixedActivity fields:', fa.__dataclass_fields__.keys())

# Check Priority
print('Priority.CRITICAL:', Priority.CRITICAL)

# Check TimeInterval
ti = TimeInterval(start_time='13:15', end_time='15:00')
print('TimeInterval:', ti)

# Check DueEvent and AtEvent
from cal_engine.core.domain import DueEvent, AtEvent
de = DueEvent(id='test2', name='Test Due', event_kind='due', time_interval=ti)
print('DueEvent:', de)
ae = AtEvent(id='test3', name='Test At', event_kind='at', time_interval=ti)
print('AtEvent:', ae)