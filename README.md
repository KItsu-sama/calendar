# Calendar Engine v2

Calendar Engine v2 uses an explicit four-type activity model:

- `fixed` commitments with a date or recurrence
- `flexible` activities with independent quota and session constraints
- `event` due dates and point-in-time reminders
- `exception` occurrence overrides

## Calendar JSON

```json
{
  "version": 2,
  "activities": [],
  "exceptions": [],
  "relationships": []
}
```

## CLI

```text
python main.py --load calendar.json data validate
python main.py --load calendar.json schedule show --start 2026-12-21 --end 2026-12-27
python main.py --load calendar.json schedule generate
python main.py --load calendar.json analyze conflicts
python main.py --load calendar.json analyze quota
python main.py --load calendar.json --save calendar.json rule add --json '<activity JSON>'
python main.py --load calendar.json --save calendar.json exception add --json '<exception JSON>'
```

The v2 JSON schema is defined by `cal_engine/core/models.py`.
