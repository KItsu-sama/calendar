"The GUI's command bar: the CLI grammar, run against an in-memory calendar.\n\nNothing here touches Tk or the disk. ``run_command`` takes the current\n``CalendarState`` and returns a ``CommandResult``; when the command changed the\ncalendar, ``result.state`` is the new state and the caller decides how to save\nit (the window saves it atomically, with undo).\n\nIt reuses the CLI's own parsers and the engine's operations, so a command\nbehaves exactly as it does on the command line:\n\n    add --fixed gym --days mon wed --time 17:00-18:00\n    add --fixed lunch --daily --time 12:00-13:00 --except sunday\n    add --temp-fixed dentist --date 18/11 --time 07:00-08:00\n    add --todo homework --days mon wed fri --min 30m --max 90m --due fri 21:00\n    move gym --to sat --date 2026-11-23\n    cancel gym --date 2026-11-18\n    exception gym --date 2026-11-25 --time 18:00-19:00\n    change gym --time 18:00-19:00\n    remove gym\n    schedule --from 2026-11-16 --to 2026-11-22\n    free --date 2026-11-18\n    conflicts --from 2026-11-16 --to 2026-11-22\n    preview --fixed gym --days wed --time 17:00-18:00 --on 2026-11-18\n\nA leading ``cal``/``--`` is optional. An activity may be named by its ID or, if\nthat is unambiguous, by its name.\n"
from __future__ import annotations
_D='\n'
_C='--'
_B=True
_A=None
import contextlib,io,shlex
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from..cli.arguments import _activity_from_tokens,_direct_parser,_parse_cli_date,_query_parser,_source_date
from..cli.errors import CLIError
from..cli.mutations import _updated_rule
from..cli.queries import _query_range
from..core.domain import OccurrenceAction
from..core.operations import OperationError,add_activity,change_activity,conflicts_in_schedule,create_exception,preview_activity,remove_activity
from..cli.parser import CommandParseError,parse_day_date,parse_time_range
from..core.storage import CalendarState,StorageError
from..core.resolver import ScheduleResolver
from..groups.group_schedule import is_generated_rule_id
MUTATIONS={'add','remove','change','move','cancel','exception'}
QUERIES={'schedule','free','conflicts','check','preview'}
PRIMARY={'fixed','todo','optional','temp-fixed'}
HELP='Commands (a leading "cal" or "--" is optional)\n\nAdd\n  add --fixed gym --days mon wed --time 17:00-18:00\n  add --fixed lunch --daily --time 12:00-13:00 --except sunday\n  add --temp-fixed dentist --date 18/11 --time 07:00-08:00\n  add --todo homework --days mon wed fri --min 30m --max 90m --due fri 21:00\n\nChange one day only\n  cancel gym --date 2026-11-18\n  move gym --to sat --date 2026-11-23\n  exception gym --date 2026-11-25 --time 18:00-19:00\n\nChange the rule\n  change gym --time 18:00-19:00 --days tue thu\n  remove gym\n\nLook\n  schedule --from 2026-11-16 --to 2026-11-22\n  free --date 2026-11-18\n  conflicts --from 2026-11-16 --to 2026-11-22\n  preview --fixed gym --days wed --time 17:00-18:00 --on 2026-11-18\n\nName an activity by its ID or by its name. Timetable slots are edited on the grid.'
@dataclass
class CommandResult:
	ok:bool;text:str;state:CalendarState|_A=_A;action:str='';activity_id:str='';focus:date|_A=_A
	@property
	def changed(self):return self.state is not _A
def _fail(message):return CommandResult(False,message)
def _when(item):B,A=item.start,item.end;C='24:00'if A.date()>B.date()and A.hour==0 and A.minute==0 else f"{A:%H:%M}";return f"{B:%a %d %b}  {B:%H:%M}–{C}"
def _tokens(text):
	C='-';A=shlex.split(text.strip())
	while A and A[0].lower()in{'cal','python','main.py','python3'}:A.pop(0)
	if not A:raise CLIError('Type a command, or ? for examples.')
	D=A[0].lstrip(C).lower()
	if D not in MUTATIONS|QUERIES:raise CLIError(f"“{A[0]}” isn’t a command. Try add, cancel, move, change, remove, schedule, free, conflicts or preview.")
	B=A[1:]
	if B and B[0].lstrip(C).lower()in PRIMARY:B[0]=_C+B[0].lstrip(C).lower()
	return[_C+D]+B
def _resolve(state,token):
	'An ID, or a name that matches exactly one activity.';C=state;A=token
	if C.get_activity(A):return A
	B=[B for B in C.activities if B.name.casefold()==A.casefold()]
	if len(B)==1:return B[0].id
	if len(B)>1:raise CLIError(f"More than one activity is called “{A}”. Use its ID: "+', '.join(A.id for A in B[:4]))
	raise CLIError(f"No activity called “{A}”.")
def _guard(rule_id):
	if is_generated_rule_id(rule_id):raise CLIError('That belongs to a timetable. Edit it from its slot on the grid.')
def _summary(result):
	A=result;B=[f"{A.status}: {A.action.lower()} {A.activity_id}"]
	if A.reason:B.append(A.reason)
	for C in A.changes:B.append(f"  moves {C.activity_id} to {C.new_start:%a %d %b %H:%M}–{C.new_end:%H:%M}")
	for D in A.conflicts:B.append(f"  conflicts with {D.name}  {_when(D)}")
	return _D.join(B)
def _mutate(action,rest,state,reference):
	G=action;E=reference;D=rest;C=state
	if G=='--add':
		if not D:raise CLIError('add needs an activity, e.g. add --fixed gym --weekly --days mon wed --time 17:00-18:00')
		K,O=_activity_from_tokens(D,E);B=add_activity(C,K,E)
	else:
		if not D or D[0].startswith(_C):raise CLIError(f"{G[2:]} needs the activity’s name or ID first.")
		D=[_resolve(C,D[0])]+D[1:];_guard(D[0]);A=_direct_parser(G).parse_args(D)
		if G=='--remove':B=remove_activity(C,A.name)
		elif G=='--change':L=_updated_rule(C.require_activity(A.name),A,E);M=_parse_cli_date(A.date,E)if A.date else _A;B=change_activity(C,L,E,M)
		else:
			F=_source_date(C,A,E)
			if G=='--move':B=create_exception(C,A.name,OccurrenceAction.MOVE,F,parse_day_date(A.to,F))
			elif G=='--cancel':B=create_exception(C,A.name,OccurrenceAction.CANCEL,F)
			else:
				if A.cancel and A.destination:raise CLIError('exception can’t combine --cancel and --move.')
				if A.cancel:B=create_exception(C,A.name,OccurrenceAction.CANCEL,F)
				elif A.destination:N=parse_time_range(A.time)if A.time else _A;B=create_exception(C,A.name,OccurrenceAction.MOVE,F,parse_day_date(A.destination,F),N)
				elif A.time:B=create_exception(C,A.name,OccurrenceAction.CHANGE_TIME,F,F,parse_time_range(A.time))
				else:raise CLIError('exception needs --cancel, --move DAY or --time HH:MM-HH:MM.')
	H=_summary(B)
	if B.status=='REQUIRES_AI':return CommandResult(False,H+'\nThis needs a judgment call, so nothing was changed. On the command line, --generate-prompt writes the prompt for it.',action=B.action,activity_id=B.activity_id)
	I=_A
	for J in ScheduleResolver(B.state.document).build_actual_schedule(E,E+timedelta(days=60)):
		if J.activity_id==B.activity_id:I=J.start.date();break
	return CommandResult(_B,H,B.state,B.action,B.activity_id,I)
def _query(action,rest,state,reference):
	Q='name';L='overlap_end';K='overlap_start';G=reference;F=state;C=rest;B=action
	if B=='--preview'or B=='--conflicts'and C and C[0].startswith(_C)and C[0][2:]in PRIMARY:R,M=_activity_from_tokens(C,G);return CommandResult(_B,_summary(preview_activity(F,R,M)),focus=M)
	I=_query_parser(B).parse_args(C)
	if B=='--check':A,D=G,G+timedelta(days=6)
	else:A,D=_query_range(I,G)
	if B=='--schedule':S=ScheduleResolver(F.document).build_actual_schedule(A,D);E=[f"{_when(A)}  {A.name}"for A in sorted(S,key=lambda i:i.start)];return CommandResult(_B,_D.join(E)or'Nothing scheduled.',focus=A)
	if B=='--free':H=datetime.combine(A,datetime.min.time()),datetime.combine(D+timedelta(days=1),datetime.min.time());N=ScheduleResolver(F.document);T=N.calculate_free_time(N.build_actual_schedule(A,D),*H);E=[f"{_when(A)}  ({int((A.end-A.start).total_seconds()//60)} min)"for A in T];return CommandResult(_B,_D.join(E)or'No free time.',focus=A)
	J=conflicts_in_schedule(F,A,D)
	if I.time:H=parse_time_range(I.time);O=tuple(int(A)for A in H.start_time.split(':'));P=tuple(int(A)for A in H.end_time.split(':'));U,V=O[0]*60+O[1],P[0]*60+P[1];J=[A for A in J if datetime.fromisoformat(A[K]).hour*60+datetime.fromisoformat(A[K]).minute<V and datetime.fromisoformat(A[L]).hour*60+datetime.fromisoformat(A[L]).minute>U]
	E=[f"{datetime.fromisoformat(A[K]):%a %d %b  %H:%M}–{datetime.fromisoformat(A[L]):%H:%M}  {A["left"][Q]} × {A["right"][Q]}"for A in J];return CommandResult(_B,_D.join(E)or'No conflicts.',focus=A)
def run_command(text,state,reference=_A):
	'Run one command. Never raises for bad input; returns ``ok=False`` with a plain message.';C=state;A=reference;A=A or date.today()
	if text.strip()in{'?','help','--help'}:return CommandResult(_B,HELP)
	D=io.StringIO()
	try:
		with contextlib.redirect_stderr(D):
			E=_tokens(text);B,F=E[0],E[1:]
			if B[2:]in MUTATIONS:return _mutate(B,F,C,A)
			return _query(B,F,C,A)
	except SystemExit:G=D.getvalue().strip().splitlines();return _fail(G[-1].split(': ',1)[-1]if G else'That command isn’t valid. Type ? for examples.')
	except(CLIError,OperationError,CommandParseError,StorageError,ValueError,KeyError)as H:return _fail(str(H).strip('\'"'))