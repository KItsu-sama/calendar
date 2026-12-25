'Interactive command builder for the calendar CLI.'
from __future__ import annotations
_X='--between'
_W='Allowed time window, or Enter to skip: '
_V='Time range (HH:MM-HH:MM): '
_U='--move-to'
_T='Preferred move-to day, or Enter to skip: '
_S='--flexible'
_R='Flexible? (y/n): '
_Q='--changeable'
_P='Changeable? (y/n): '
_O='7. Exit'
_N='--load'
_M='Available calendar files:'
_L='--date'
_K='%H:%M'
_J='calendar.json'
_I='No changes made.'
_H=False
_G=None
_F='--time'
_E='3'
_D='> '
_C='2'
_B='1'
_A=True
import shlex,subprocess,sys
from datetime import date,datetime,timedelta
from pathlib import Path
from typing import Callable
from jsonschema.exceptions import ValidationError
from.terminal import Terminal
from..scheduling.duration import parse_duration_minutes
from..core.domain import ActivityException,CalendarDocument,FixedActivity,validate_calendar_document
from..cli.parser import parse_command,parse_day_date,parse_dm_date,parse_time_range
from..core.storage import CalendarState
class _InteractionCancelled(Exception):0
def _calendar_candidates():
	G='*.json';F='data';H=[Path.cwd(),Path(__file__).resolve().parents[1]];B=[];C=set()
	for A in H:
		I=A/F/_J,A/_J;J=[A for A in sorted(A.glob(G))+sorted((A/F).glob(G))if'calendar'in A.name.lower()]
		for D in(*I,*J):
			E=D.resolve()
			if E not in C:B.append(D);C.add(E)
	return B
def _available_calendars():A=_calendar_candidates();return[A for A in A if A.is_file()]
def _display_calendars(terminal,calendar_path):
	'Print available calendar files and the active calendar path.\n\n    Shared by the interactive helper (``Help``) and the read-only CLI queries\n    so both render calendars identically.\n    ';B=calendar_path;A=terminal;C=_available_calendars();A.rule('Calendars')
	if C:
		A.info(_M)
		for D in C:print(f"  {D}")
	else:A.info('No calendar files found; a new calendar will be created at:');print(f"  {B}")
	A.info(f"Active calendar: {B}")
class Help:
	def __init__(A,calendar_path=_G,debug_enabled=_H):B=calendar_path;A.python=sys.executable;A.entrypoint=Path(__file__).resolve().parents[2]/'main.py';A.calendar_path=Path(B)if B else A._default_calendar_path();A.terminal=Terminal();A.debug_enabled=debug_enabled
	@classmethod
	def _default_calendar_path(B):
		for A in _calendar_candidates():
			if A.is_file():return A
		return Path.cwd()/_J
	@staticmethod
	def _input(prompt):
		try:return input(prompt).strip()
		except(EOFError,KeyboardInterrupt):raise _InteractionCancelled from _G
	def _run(B,args):
		C='--debug';A=args
		if B.debug_enabled and C not in A:A=[*A,C]
		D=subprocess.run([B.python,str(B.entrypoint),*A]);return D.returncode
	def _run_query(A,args):B=[_N,str(A.calendar_path)]if A.calendar_path.is_file()else[];return A._run([*B,*args])
	def _run_mutation(A,args):B=[_N,str(A.calendar_path)]if A.calendar_path.is_file()else[];return A._run([*B,'--save',str(A.calendar_path),*args])
	def _ask_choice(A,prompt,choices):
		B=choices
		while _A:
			C=A._input(prompt)
			if C in B:return C
			A.terminal.warning(f"Choose one of: {", ".join(sorted(B))}.")
	def _ask_yes_no(A,prompt):
		while _A:
			B=A._input(prompt).lower()
			if B in{'y','yes'}:return _A
			if B in{'n','no'}:return _H
			A.terminal.warning('Enter y or n.')
	def _ask_exit(A):B=A._ask_yes_no('Exit? (y/n): ');return B
	def _ask_value(B,prompt,validator,optional=_H):
		while _A:
			A=B._input(prompt)
			if optional and not A:return''
			try:validator(A);return A
			except ValueError as C:B.terminal.error(f"Invalid value: {C}")
	@staticmethod
	def _validate_clock(value):datetime.strptime(value,_K)
	@classmethod
	def _validate_time_range(D,value):
		A=parse_time_range(value);B=datetime.strptime(A.start_time,_K);C=datetime.strptime(A.end_time,_K)
		if B>=C:raise ValueError('the end time must be later than the start time.')
	@staticmethod
	def _validate_duration(value):
		if parse_duration_minutes(value)<=0:raise ValueError('duration must be greater than zero.')
	@staticmethod
	def _validate_date(value):parse_dm_date(value,date.today())
	@staticmethod
	def _validate_day(value):parse_day_date(value,date.today())
	@classmethod
	def _validate_days(B,value):
		A=value.split()
		if not A:raise ValueError('enter at least one weekday.')
		for C in A:B._validate_day(C)
	@staticmethod
	def _validate_definition(tokens):
		A=parse_command('cal '+shlex.join(tokens))
		if isinstance(A,ActivityException):B=FixedActivity(id=A.target_activity_id,name=A.target_activity_id,date=A.occurrence_date,start_time='00:00',end_time='00:01');validate_calendar_document(CalendarDocument(activities=[B],exceptions=[A]))
		else:validate_calendar_document(CalendarDocument(activities=[A]))
	def _select_calendar(A):
		C=_available_calendars()
		if not C:
			A.terminal.warning('No existing calendar files were found.');B=A._input('Calendar file path for the new calendar: ')
			if not B:A.terminal.error('Calendar path required.');return 2
			A.calendar_path=Path(B);return 0
		A.terminal.info(_M)
		for(F,B)in enumerate(C,start=1):G=' (active)'if B.resolve()==A.calendar_path.resolve()else'';print(f"{F}. {B}{G}")
		A.terminal.print('Enter a number or a path to another existing calendar.')
		while _A:
			D=A._input(_D)
			if D.isdigit()and 1<=int(D)<=len(C):E=C[int(D)-1]
			else:E=Path(D).expanduser()
			if E.is_file():
				try:CalendarState.load(E)
				except ValueError as H:A.terminal.error(f"Could not use calendar: {H}");continue
				A.calendar_path=E;return 0
			A.terminal.warning('Choose a listed file or enter the path to an existing calendar.')
	def assist(A,error=_G):
		'Interactive helper for CLI parse/usage errors.'
		try:return A._assist(error)
		except _InteractionCancelled:print();return 2
	def _assist(A,error=_G):
		F='--schedule';C=error
		if C:A.terminal.console.print(f"[error]Error:[/error] {C}");print('',file=sys.stderr)
		_display_calendars(A.terminal,A.calendar_path)
		while _A:
			A.terminal.rule('What do you want to do?');print('1. Show command help');print("2. View today's schedule");print("3. View this week's schedule");print('4. Create an activity');print('5. Change or remove activities');print('6. Select a calendar file');print(_O);B=A._ask_choice(_D,{_B,_C,_E,'4','5','6','7'})
			if B==_B:A._run(['-h'])
			elif B==_C:A._run_query([F,_L,date.today().isoformat()])
			elif B==_E:D=date.today();E=D-timedelta(days=D.weekday());G=E+timedelta(days=6);A._run_query([F,'--from',E.isoformat(),'--to',G.isoformat()])
			elif B=='4':A.create_activity()
			elif B=='5':A.manage_activities()
			elif B=='6':A._select_calendar();_display_calendars(A.terminal,A.calendar_path)
			elif B=='7':return 0
	def help(A):'Backward-compatible entry point.';return A.assist()
	def create_activity(A):
		'Interactive helper for creating an activity.'
		try:A._create_activity()
		except _InteractionCancelled:print();return 2
		return 0
	def _create_activity(A):
		A.terminal.rule('Create activity');print('1. Fixed activity (scheduled at specific times)');print('2. Todo activity (flexible duration, with deadline)');print('3. Optional activity (low priority, flexible scheduling)');print('4. Temporary fixed activity (one-time fixed schedule)');print('5. Exception (cancel or move an occurrence)');print('6. Back');print(_O);B=A._ask_choice(_D,{_B,_C,_E,'4','5','6','7'});C={_B:A.build_fixed,_C:A.build_todo,_E:A.build_optional,'4':A.build_temp_fixed,'5':A.build_exception,'6':A._assist}
		if B in C:C[B]()
		return 0
	def _ask_name(A):
		while _A:
			B=A._input('Enter activity name: ')
			if B:return B
			A.terminal.error('Name required.')
	def _ask_recurrence(A,allow_once=_A):
		C=allow_once;A.terminal.rule('Recurrence');print('1. Daily (--daily)');print('2. Weekly on specific days (--days)')
		if C:print('3. Once (no recurrence)')
		G={_B,_C,_E}if C else{_B,_C};D=A._ask_choice(_D,G)
		if D==_B:
			B=['--daily'];E=A._ask_value('Except days (e.g. sat sun), or Enter to skip: ',A._validate_days,optional=_A)
			if E:B.extend(['--except',*E.split()])
			return B
		if D==_C:
			H=A._ask_value('Enter days (e.g. mon wed fri): ',A._validate_days);B=['--days',*H.split()];F=A._ask_value('Until date (D/M, or Enter to skip): ',A._validate_date,optional=_A)
			if F:B.extend(['--until',F])
			return B
		return[]
	def _ask_priority(B):
		while _A:
			A=B._input('Priority (HIGH/NORMAL/LOW), or Enter to skip: ').upper()
			if not A:return[]
			if A in{'HIGH','NORMAL','LOW'}:return['--priority',A]
			print('Choose HIGH, NORMAL, or LOW.')
	def _ask_modifiers(A):
		B=[]
		if A._ask_yes_no(_P):B.append(_Q)
		if A._ask_yes_no(_R):B.append(_S)
		C=A._ask_value(_T,A._validate_day,optional=_A)
		if C:B.extend([_U,C])
		B.extend(A._ask_priority());return B
	def _ask_duration_constraints(A):
		E='Maximum duration (e.g. 2h): ';print('Duration:');print('1. Exact duration (--duration)');print('2. Minimum and maximum (--min/--max)');print('3. Skip duration');C=A._ask_choice(_D,{_B,_C,_E})
		if C==_B:F=A._ask_value('Duration (e.g. 2h, 90m): ',A._validate_duration);return['--duration',F]
		if C==_C:
			D=A._ask_value('Minimum duration (e.g. 30m): ',A._validate_duration);B=A._ask_value(E,A._validate_duration)
			while parse_duration_minutes(B)<parse_duration_minutes(D):print('Maximum duration must be at least the minimum.');B=A._ask_value(E,A._validate_duration)
			return['--min',D,'--max',B]
		return[]
	def _confirm_and_add(A,definition):
		B=definition
		try:A._validate_definition(B)
		except(ValueError,ValidationError)as D:A.terminal.error(f"Invalid activity: {D}");return 2
		print(f"Preview: {" ".join(shlex.quote(A)for A in B)}");C=A._run_query(['--preview',*B])
		if C:return C
		if not A._ask_yes_no('Add this activity to the active calendar? (y/n): '):A.terminal.info(_I);return 0
		return A._run_mutation(['--add',*B])
	def build_fixed(A):
		B=['--fixed',A._ask_name(),*A._ask_recurrence()];B.extend([_F,A._ask_value(_V,A._validate_time_range)])
		if A._ask_yes_no(_P):B.append(_Q)
		if A._ask_yes_no(_R):B.append(_S)
		C=A._ask_value(_T,A._validate_day,optional=_A)
		if C:B.extend([_U,C])
		B.extend(A._ask_priority());return A._confirm_and_add(B)
	def build_todo(A):
		B=['--todo',A._ask_name()];B.extend(A._ask_duration_constraints());print('Due date:');D=A._ask_value('Day (mon/tue/.../sun): ',A._validate_day);E=A._ask_value('Time (HH:MM): ',A._validate_clock);B.extend(['--due',D,E]);C=A._ask_value(_W,A._validate_time_range,optional=_A)
		if C:B.extend([_X,C])
		B.extend(A._ask_priority());return A._confirm_and_add(B)
	def build_optional(A):
		B=['--optional',A._ask_name(),*A._ask_recurrence()];C=A._ask_value('Time range (HH:MM-HH:MM), or Enter to skip: ',A._validate_time_range,optional=_A)
		if C:B.extend([_F,C])
		B.extend(A._ask_duration_constraints());D=A._ask_value(_W,A._validate_time_range,optional=_A)
		if D:B.extend([_X,D])
		if A._ask_yes_no('Add a due day and time? (y/n): '):E=A._ask_value('Due day (mon/tue/.../sun): ',A._validate_day);F=A._ask_value('Due time (HH:MM): ',A._validate_clock);B.extend(['--due',E,F])
		B.extend(A._ask_priority());return A._confirm_and_add(B)
	def build_temp_fixed(A):B=['--temp-fixed',A._ask_name()];C=A._ask_value('Date (D/M): ',A._validate_date);B.extend([_L,C]);D=A._ask_value(_V,A._validate_time_range);B.extend([_F,D]);B.extend(A._ask_modifiers());return A._confirm_and_add(B)
	def build_exception(A):
		D=A._ask_name();E=A._ask_value('Date of occurrence (D/M): ',A._validate_date);A.terminal.rule('Action');print('1. Cancel this occurrence');print('2. Move this occurrence');F=A._ask_choice(_D,{_B,_C});B=['--exception',D,_L,E]
		if F==_B:B.append('--cancel')
		else:
			G=A._ask_value('Move to day (mon/tue/.../sun): ',A._validate_day);B.extend(['--move',G]);C=A._ask_value('New time range, or Enter to skip: ',A._validate_time_range,optional=_A)
			if C:B.extend([_F,C])
		try:A._validate_definition(B)
		except(ValueError,ValidationError)as H:A.terminal.error(f"Invalid exception: {H}");return 2
		print(f"Preview: {" ".join(shlex.quote(A)for A in B)}")
		if not A._ask_yes_no('Apply this exception to the active calendar? (y/n): '):A.terminal.info(_I);return 0
		return A._run_mutation(B)
	def manage_activities(A):
		try:A._manage_activities()
		except _InteractionCancelled:print();return 2
		return 0
	def _manage_activities(A):
		if not A.calendar_path.is_file():A.terminal.error(f"Calendar file does not exist: {A.calendar_path}");return 2
		try:C=CalendarState.load(A.calendar_path)
		except ValueError as I:A.terminal.error(f"Could not load calendar: {I}");return 2
		if not C.activities:A.terminal.info('The active calendar has no activities.');return 0
		A.terminal.rule('Activities')
		for(J,B)in enumerate(C.activities,start=1):print(f"{J}. {B.name} ({B.id})")
		while _A:
			D=A._input('Select an activity number, or 0 to go back: ')
			if D=='0':return 0
			if D.isdigit()and 1<=int(D)<=len(C.activities):B=C.activities[int(D)-1];break
			A.terminal.warning('Select a listed activity number.')
		A.terminal.rule('What would you like to change?');print('1. Change time');print('2. Change priority');print('3. Change recurrence');print('4. Remove activity');print('5. Back');E=A._ask_choice(_D,{_B,_C,_E,'4','5'})
		if E=='5':return 0
		if E=='4':
			print(f"Preview: remove activity {B.id}")
			if not A._ask_yes_no('Remove this activity? (y/n): '):A.terminal.info(_I);return 0
			A._run_mutation(['--remove',B.id]);return 0
		if E==_B:K=A._ask_value('New time range (HH:MM-HH:MM): ',A._validate_time_range);F=[_F,K]
		elif E==_C:
			G=A._ask_priority()
			if not G:A.terminal.info('Priority was not changed.');return 0
			F=G
		else:L=A._ask_recurrence(allow_once=_H);F=L
		H=['--change',B.id,*F];print(f"Preview: {" ".join(shlex.quote(A)for A in H)}")
		if not A._ask_yes_no('Apply this change? (y/n): '):A.terminal.info(_I);return 0
		A._run_mutation(H);return 0