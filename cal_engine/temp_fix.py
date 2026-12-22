content = open(r'd:\\cal-engine (1)\\cal_engine\\cli\\mutations.py').read()
# Replace first occurrence with more context
old1 = '    if args.command == \"data\" and args.data_command == \"restore\":\n        if not args.load:\n            raise ValueError(\"data restore requires --load.\")\n        if not args.save:\n            raise ValueError(\"data restore requires --save.\")\n        from ..core.v2_storage import CalendarState\n'
new1 = '    if args.command == \"data\" and args.data_command == \"restore\":\n        if not args.load:\n            raise ValueError(\"data restore requires --load.\")\n        if not args.save:\n            raise ValueError(\"data restore requires --save.\")\n        from ..core.storage import CalendarState\n'
content = content.replace(old1, new1, 1)  # Only replace once
open(r'd:\\cal-engine (1)\\cal_engine\\cli\\mutations.py', 'w').write(content)
print('Done first replacement')