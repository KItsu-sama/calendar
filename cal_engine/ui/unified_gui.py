'The calendar window: Google Calendar-inspired interface for events, timetables, and groups.\n\nDesign notes\n- Clean Material/Google Calendar aesthetic: crisp white grid, subtle hairline rules,\n  Google Blue accents, solid event blocks, and a Material Dark theme (Ctrl+D).\n- Everything is edited in place: drag on the grid to block out time, click a block\n  to edit it, drag the corner fill handle on timetable slots to copy across days/periods.\n- Every change is validated and written to both files atomically via CoordinatedStore.\n  Ctrl+Z undoes any change without confirmation dialogs.\n'
from __future__ import annotations
_B9='The event must end after it starts.'
_B8='Edit event'
_B7='Calendar JSON'
_B6='New event'
_B5='<FocusIn>'
_B4='<Button-5>'
_B3='<Button-4>'
_B2='<MouseWheel>'
_B1='override_policy'
_B0='frame'
_A_='block'
_Az='disabled'
_Ay='*.json'
_Ax='<Escape>'
_Aw='<Double-Button-1>'
_Av='Conflicts'
_Au='Seg.Toolbutton'
_At='TCombobox'
_As='TEntry'
_Ar='<Configure>'
_Aq='<space>'
_Ap='hand2'
_Ao='#F28B82'
_An='CRITICAL'
_Am='#5F6368'
_Al='#3C4043'
_Ak='#1A73E8'
_Aj='RULE_STRONG'
_Ai='ACCENT_HOVER'
_Ah='extra'
_Ag='That timetable no longer exists.'
_Af='!disabled'
_Ae='values'
_Ad='All files'
_Ac='cancel'
_Ab='Save'
_Aa='Ends'
_AZ='Starts'
_AY='flat'
_AX='units'
_AW='vertical'
_AV='<Button-1>'
_AU='school_week'
_AT='kind'
_AS='FREE_FILL'
_AR='BREAK_FILL'
_AQ='TODAY_TINT'
_AP='NOW_LINE'
_AO='Every day'
_AN='last'
_AM='group'
_AL='timetable'
_AK='Day.Toolbutton'
_AJ='Nav.TButton'
_AI='Danger.TButton'
_AH='readonly'
_AG='period_minutes'
_AF='breaks'
_AE='HIGH'
_AD='WARN'
_AC='act_id'
_AB='range'
_AA='ghost'
_A9='custom'
_A8='No group'
_A7='Every week'
_A6='empty'
_A5='first'
_A4='move'
_A3='both'
_A2='place_tag'
_A1='event'
_A0='ACCENT_SOFT'
_z='ew'
_y='<Return>'
_x='tid'
_w='s'
_v='all'
_u='write'
_t='description'
_s='PRIORITY'
_r='SURFACE_HOVER'
_q='Accent.TButton'
_p='Week'
_o='days'
_n='ERROR'
_m='nw'
_l='HEADER'
_k='group_ids'
_j='Month'
_i='INK_FAINT'
_h='end'
_g='start'
_f='end_time'
_e='day'
_d='Once'
_c='#202124'
_b='NORMAL'
_a='priority'
_Z='slot'
_Y='activities'
_X='groups'
_W='#FFFFFF'
_V='break'
_U='start_time'
_T='right'
_S='period'
_R='PAPER'
_Q='Quiet.TButton'
_P='timetables'
_O='CONTROL_EDGE'
_N='RULE'
_M=False
_L='WHITE'
_K=True
_J='ACCENT'
_I='INK_SOFT'
_H='name'
_G='INK'
_F='id'
_E='w'
_D='left'
_C='x'
_B='PANEL'
_A=None
import calendar as month_calendar,copy,json,re,shutil,tkinter as tk
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from pathlib import Path
from tkinter import filedialog,messagebox,ttk,font as tkfont
from typing import Any,Callable
from..core.domain import FixedActivity,FlexibleActivity,OccurrenceAction,Priority,RecurrenceRule,RecurrenceType,SchedulingPolicy,TimeInterval
from..core.operations import conflicts_in_schedule,create_exception
from..core.storage import CalendarState
from..core.resolver import ScheduleResolver
from..core.transactional_persistence import CoordinatedStore
from..groups.group_schedule import CONFIG_VERSION,apply_timetables,export_to_calendar,generated_rule_id,is_generated_rule_id,load_config,lookup_generated_block,validate_config
from..scheduling.change_log import log_change
from..scheduling.review import export_commands
from.commands import HELP as COMMAND_HELP,run_command
LIGHT_PALETTE={_R:_W,_B:'#F8F9FA',_l:_W,_L:_W,_r:'#F1F3F4',_J:_Ak,_Ai:'#1557B0',_A0:'#E8F0FE',_G:_Al,_I:_Am,_i:'#70757A',_N:'#DADCE0',_Aj:'#DADCE0',_O:'#00FFFF',_AP:'#EA4335',_AQ:'#F8FAFD',_AR:'#F1F3F4',_AS:'#E6F4EA',_n:'#D93025',_AD:'#E37400',_s:{_An:('#D93025','#A50E0E',_W),_AE:('#F29900','#E37400',_W),_b:(_Ak,'#174EA6',_W),'LOW':('#1E8E3E','#137333',_W)}}
DARK_PALETTE={_R:_c,_B:'#292A2D',_l:_c,_L:'#303134',_r:_Al,_J:'#8AB4F8',_O:'#00FFFF',_Ai:'#AECBFA',_A0:'#394457',_G:'#E8EAED',_I:'#9AA0A6',_i:'#80868B',_N:_Al,_Aj:_Am,_O:_Am,_AP:_Ao,_AQ:'#28292D',_AR:'#35363A',_AS:'#26382C',_n:_Ao,_AD:'#FDD663',_s:{_An:(_Ao,'#EE675C',_c),_AE:('#FDD663','#FCC934',_c),_b:('#8AB4F8','#669DF6',_c),'LOW':('#81C995','#5BB974',_c)}}
PRIORITY_LABELS=[(_An,'Critical'),(_AE,'High'),(_b,'Normal'),('LOW','Low')]
PRIORITY_LABEL=dict(PRIORITY_LABELS)
DARK_MODE=_M
def _get_palette():return DARK_PALETTE if DARK_MODE else LIGHT_PALETTE
DAYS=['MON','TUE','WED','THU','FRI','SAT','SUN']
DAY_SHORT=['MON','TUE','WED','THU','FRI','SAT','SUN']
DAY_LONG=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
SNAP=15
def _minutes(value):A,B=map(int,value.split(':'));return A*60+B
def _clock(value):A=value;return f"{A//60:02d}:{A%60:02d}"
def parse_time(text):
	'Accept 9, 930, 9:30, 09:30, 9.30 and return minutes after midnight.';B=text;A=B.strip().replace('.',':').replace('h',':')
	try:
		if':'in A:E,F=A.split(':',1);C,D=int(E),int(F or 0)
		elif A.isdigit():C,D=(int(A),0)if len(A)<=2 else(int(A[:-2]),int(A[-2:]))
		else:raise ValueError
	except ValueError:raise ValueError(f"“{B}” isn’t a time. Use a form like 9:30 or 13:00.")from _A
	if not(0<=C<=23 and 0<=D<=59):raise ValueError(f"“{B}” isn’t a valid time of day.")
	return C*60+D
def parse_date(text):
	A='/';B=text.strip()
	try:return date.fromisoformat(B)
	except ValueError:0
	C=B.replace('-',A).replace('.',A).split(A)
	try:
		if len(C)==3:D,E,F=(int(A)for A in C);return date(F,E,D)
	except ValueError:0
	raise ValueError(f"“{text}” isn’t a date. Use 2026-10-28 or 28/10/2026.")
def week_start(day):return day-timedelta(days=day.weekday())
def clean_id(text,what):
	A=text.strip()
	if not A:raise ValueError(f"Give the {what} an ID.")
	if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_\\-]*',A)or'__'in A:raise ValueError(f"A {what} ID uses letters, digits, “-” and single “_” only (no spaces).")
	return A
def unique_id(base,taken):
	B,A=1,f"{base}_1"
	while A in taken:B+=1;A=f"{base}_{B}"
	return A
def allocate_id(base,taken):
	C=taken;A=base
	if A not in C:return A
	D,B=2,f"{A}_2"
	while B in C:D+=1;B=f"{A}_{D}"
	return B
def slug_id(text):A=re.sub('[^A-Za-z0-9]+','_',text.strip()).strip('_').casefold();return A or _A1
def slot_layout(timetable):
	'The ordered slots and breaks that make up one day of a timetable.';C=timetable;H=sorted(C.get(_AF,[]),key=lambda b:_minutes(b[_U]));A=_minutes(C[_U]);D=_minutes(C[_f]);I=max(1,int(C.get(_AG,45)));E,F=1,[]
	for K in range(500):
		if A>=D:break
		G=next((B for B in H if _minutes(B[_U])==A),_A)
		if G:B=min(_minutes(G[_f]),D);F.append({_AT:_V,_g:A,_h:B,_H:G.get(_H,'Break')});A=max(B,A+1);continue
		J=[_minutes(B[_U])for B in H if _minutes(B[_U])>A];B=min(A+I,min(J,default=D),D)
		if B<=A:break
		F.append({_AT:_Z,_S:E,_g:A,_h:B});A,E=B,E+1
	return F
def empty_config():return{'version':CONFIG_VERSION,_X:[],_P:[]}
def _school_template():return{_X:[{_F:'school',_H:'School',_t:'Weekday school timetable'}],_P:[{_F:_AU,_H:'School week',_t:'',_A2:'',_o:['MON','TUE','WED','THU','FRI'],_U:'06:30',_f:'11:15',_AG:45,_AF:[{_F:'recess',_H:'Giải lao',_U:'08:30',_f:'09:00',_a:_AE,_B1:'never'}],_Y:[]}]}
@dataclass
class Block:
	kind:str;start:datetime;end:datetime;name:str;priority:str=_b;rule:Any=_A;tt:dict|_A=_A;act:dict|_A=_A;period:int=0
	@property
	def key(self):A=self;return A.kind,A.start.isoformat(),A.name
	@property
	def start_min(self):return self.start.hour*60+self.start.minute
	@property
	def end_min(self):A=self;return 1440 if A.end.date()>A.start.date()else A.end.hour*60+A.end.minute
class Chips(tk.Frame):
	'Google-style color-coded priority chips.'
	def __init__(A,master,options,variable,font,use_default=_M):
		B=variable;E=_get_palette();super().__init__(master,bg=E[_B]);A.variable=B;A.use_default=use_default;A.chips={}
		for(D,F)in options:C=tk.Label(A,text=F,font=font,padx=8,pady=4,cursor=_Ap,takefocus=_K,highlightthickness=1);C.pack(side=_D,padx=(0,4));C.bind(_AV,lambda _e,v=D:B.set(v));C.bind(_Aq,lambda _e,v=D:B.set(v));C.bind(_y,lambda _e,v=D:B.set(v));A.chips[D]=C
		B.trace_add(_u,lambda*B:A.restyle());A.restyle()
	def restyle(C):
		A=_get_palette();C.configure(bg=A[_B]);H=C.variable.get()
		for(B,D)in C.chips.items():
			if B=='':E,F,G=A[_L],A[_I],A[_L]
			else:E,F,G=A[_s].get(B,A[_s][_b])
			if B==H:D.configure(bg=F if B==''else E,fg=G,highlightbackground=A[_G],highlightcolor=A[_G])
			else:D.configure(bg=A[_L],fg=A[_G],highlightbackground=A[_O],highlightcolor=A[_J])
class ScrollFrame(tk.Frame):
	'A vertically scrolling container. Put children in ``.body``.'
	def __init__(A,master,bg=_A):
		B=bg;B=B or _get_palette()[_B];super().__init__(master,bg=B);A.canvas=tk.Canvas(A,bg=B,highlightthickness=0);A.bar=ttk.Scrollbar(A,orient=_AW,command=A.canvas.yview);A.canvas.configure(yscrollcommand=A.bar.set);A.body=tk.Frame(A.canvas,bg=B);A._window=A.canvas.create_window(0,0,anchor=_m,window=A.body);A.bar.pack(side=_T,fill='y');A.canvas.pack(side=_D,fill=_A3,expand=_K);A.body.bind(_Ar,lambda _e:A.canvas.configure(scrollregion=A.canvas.bbox(_v)));A.canvas.bind(_Ar,lambda e:A.canvas.itemconfigure(A._window,width=e.width))
		for C in(_B2,_B3,_B4):A.bind_all(C,A._wheel,add='+')
	def set_bg(A,bg):A.configure(bg=bg);A.canvas.configure(bg=bg);A.body.configure(bg=bg)
	def _over_me(B,event):
		C=event;A=B.winfo_containing(C.x_root,C.y_root)
		while A is not _A:
			if A is B:return _K
			A=A.master
		return _M
	def _wheel(A,event):
		B=event
		if not A._over_me(B)or A.canvas.yview()==(.0,1.):return
		C=-1 if B.num==4 or getattr(B,'delta',0)>0 else 1;A.canvas.yview_scroll(C*2,_AX)
	def to_top(A):A.canvas.yview_moveto(0)
class UnifiedCalendarGUI:
	def __init__(A,root,calendar_path=_A,config_path=_A,focus=_A):
		D=config_path;C=calendar_path;B=root;A.root=B;B.title('Calendar');B.geometry('1380x860');B.minsize(1100,660);A.k=max(1.,B.winfo_fpixels('1i')/96.);A.calendar_path=Path(C)if C else Path('data/calendar.json');A.config_path=Path(D)if D else Path('data/groups_schedules.json');A.state=CalendarState();A.config=empty_config();A.view=tk.StringVar(value=_p);A.show_free=tk.BooleanVar(value=_K);A.show_free_time=tk.BooleanVar(value=_M);A.cmd_var=tk.StringVar();A.status_var=tk.StringVar(value='');A.title_var=tk.StringVar();A.anchor=date.today();A.mini_month=A.anchor.replace(day=1);A.blocks=[];A.hits=[];A.mini_hits=[];A.sel_key=_A;A.draft=_A;A.edit_rule_id=_A;A.slot_ctx=_A;A.sl_groups=[];A._group_choice={};A.tt_id=_A;A.group_sel=_A;A.hour_range=6,22;A._undo=[];A._press=_A;A._dragged=_M;A._redraw_job=_A;A._break_rows=[];A.fill_ctx=_A;A.edit_source=_A;A.handle=_A;A._fill_drag=_A;A._fill_preview=_A;A._press_ghost=_A;A._cmd_history=[];A._cmd_pos=0;A._conflicts=[];A._member_refs=[];A._chip_widgets=[];A._make_fonts();A._make_styles();A._build();A._bind_keys();A.view.trace_add(_u,lambda*B:A._on_view_change());A.show_free.trace_add(_u,lambda*B:A._redraw());A.show_free_time.trace_add(_u,lambda*B:A._redraw());A._load_data()
		if focus==_P and A.config[_P]:A._open_timetable(A.config[_P][0][_F],focus=_M)
		A._tick()
	def S(A,value):return int(round(value*A.k))
	def _make_fonts(A):
		I='DejaVu Sans';H='Noto Sans';G='Roboto';F='Segoe UI';D='bold';J=set(tkfont.families(A.root))
		def E(*A):return next((A for A in A if A in J),tkfont.nametofont('TkDefaultFont').actual('family'))
		B=E(F,G,H,'Helvetica Neue',I);C=E(F,G,H,I);A.f_ui=tkfont.Font(family=B,size=10);A.f_small=tkfont.Font(family=B,size=9);A.f_bold=tkfont.Font(family=B,size=10,weight=D);A.f_block=tkfont.Font(family=B,size=9,weight=D);A.f_hour=tkfont.Font(family=B,size=8);A.f_title=tkfont.Font(family=C,size=16);A.f_head=tkfont.Font(family=C,size=12,weight=D);A.f_num=tkfont.Font(family=C,size=15);A.f_create=tkfont.Font(family=C,size=10,weight=D);A.root.option_add('*TCombobox*Listbox.font',A.f_ui)
	def _make_styles(F):H='TCheckbutton';G='TButton';E='selected';D='focus';C='active';A=_get_palette();B=ttk.Style(F.root);B.theme_use('clam');B.configure('.',background=A[_B],foreground=A[_G],font=F.f_ui,bordercolor=A[_O],focuscolor=A[_J]);B.configure('TFrame',background=A[_B]);B.configure('TLabel',background=A[_B],foreground=A[_G]);B.configure(_As,fieldbackground=A[_L],foreground=A[_G],padding=6,bordercolor=A[_O],lightcolor=A[_L],darkcolor=A[_L]);B.map(_As,bordercolor=[(D,A[_J])]);B.configure(_At,fieldbackground=A[_L],background=A[_L],foreground=A[_G],padding=6,arrowcolor=A[_I],bordercolor=A[_O],lightcolor=A[_L],darkcolor=A[_L]);B.map(_At,bordercolor=[(D,A[_J])],fieldbackground=[(_AH,A[_L])],selectbackground=[(_AH,A[_L])],selectforeground=[(_AH,A[_G])]);B.configure(G,padding=(12,6),width=0,background=A[_L],foreground=A[_G],bordercolor=A[_O],relief=_AY);B.map(G,background=[(C,A[_r])],bordercolor=[(D,A[_J])]);B.configure(_q,background=A[_J],foreground=_c if DARK_MODE else _W,bordercolor=A[_J]);B.map(_q,background=[(C,A[_Ai])]);B.configure(_AI,background=A[_L],foreground=A[_n],bordercolor=A[_n]);B.map(_AI,background=[(C,A[_r])]);B.configure(_Q,background=A[_B],bordercolor=A[_B],foreground=A[_I]);B.map(_Q,background=[(C,A[_r])],foreground=[(C,A[_G])],bordercolor=[(D,A[_J])]);B.configure(_AJ,padding=(10,5),background=A[_l],foreground=A[_G],bordercolor=A[_O]);B.map(_AJ,background=[(C,A[_r])]);B.configure(_Au,padding=(14,5),width=0,background=A[_l],foreground=A[_I],bordercolor=A[_O]);B.map(_Au,background=[(E,A[_A0]),(C,A[_r])],foreground=[(E,A[_J])]);B.configure(_AK,padding=(4,4),width=0,background=A[_L],foreground=A[_I],bordercolor=A[_O]);B.map(_AK,background=[(E,A[_J]),(C,A[_r])],foreground=[(E,_c if DARK_MODE else _W)]);B.configure(H,background=A[_B],foreground=A[_G]);B.map(H,background=[(C,A[_B])]);B.configure('Vertical.TScrollbar',background=A[_Aj],troughcolor=A[_R],bordercolor=A[_R],arrowcolor=A[_I])
	def _recolor_tree(E,widget,old_panels,old_papers,old_whites):
		I=old_papers;H=old_panels;F=old_whites;A=widget;B=_get_palette()
		try:
			D=A.winfo_class()
			if D in('Frame','Labelframe'):
				C=A.cget('bg')
				if C in H:A.configure(bg=B[_B])
				elif C in I:A.configure(bg=B[_R])
				elif C in F:A.configure(bg=B[_L])
				else:A.configure(bg=B[_N])
			elif D=='Label':
				C=A.cget('bg');A.configure(bg=B[_L]if C in F else B[_B]);G=A.cget('fg')
				if G in(LIGHT_PALETTE[_G],DARK_PALETTE[_G]):A.configure(fg=B[_G])
				elif G in(LIGHT_PALETTE[_I],DARK_PALETTE[_I]):A.configure(fg=B[_I])
				elif G in(LIGHT_PALETTE[_i],DARK_PALETTE[_i]):A.configure(fg=B[_i])
			elif D=='Listbox':A.configure(bg=B[_L],fg=B[_G],highlightbackground=B[_O],highlightcolor=B[_J],selectbackground=B[_J],selectforeground=_c if DARK_MODE else _W)
			elif D=='Canvas':
				if A not in(E.head,E.body):A.configure(bg=B[_B])
		except tk.TclError:0
		for J in A.winfo_children():E._recolor_tree(J,H,I,F)
	def _toggle_dark_mode(A):
		global DARK_MODE;DARK_MODE=not DARK_MODE;B=_get_palette();A._make_styles();A.root.configure(bg=B[_B]);A.side.set_bg(B[_B]);A.inspector.set_bg(B[_B]);A.head.configure(bg=B[_R],highlightbackground=B[_R]);A.body.configure(bg=B[_R],highlightbackground=B[_R],highlightcolor=B[_J]);C={LIGHT_PALETTE[_B],DARK_PALETTE[_B],LIGHT_PALETTE[_l],DARK_PALETTE[_l]};D={LIGHT_PALETTE[_R],DARK_PALETTE[_R]};E={LIGHT_PALETTE[_L],DARK_PALETTE[_L]};A._recolor_tree(A.root,C,D,E);A._paint_create_btn();A._draw_legend()
		for F in A._chip_widgets:F.restyle()
		A._refresh_sidebar();A._redraw()
	def _build(A):
		B=_get_palette();C=A.root;C.configure(bg=B[_B]);C.columnconfigure(0,weight=1);C.rowconfigure(2,weight=1);D=tk.Frame(C,bg=B[_l],padx=A.S(16),pady=A.S(10));D.grid(row=0,column=0,sticky=_z);H=tk.Canvas(D,width=A.S(28),height=A.S(28),bg=B[_l],highlightthickness=0);H.pack(side=_D,padx=(0,A.S(10)));H.create_rectangle(2,2,A.S(26),A.S(26),fill=_Ak,outline='');H.create_rectangle(2,2,A.S(26),A.S(8),fill='#1557B0',outline='');H.create_text(A.S(14),A.S(17),text=str(date.today().day),fill=_W,font=A.f_small);tk.Label(D,text='Calendar',font=A.f_title,bg=B[_l],fg=B[_G]).pack(side=_D,padx=(0,A.S(24)));ttk.Button(D,text='Today',style=_AJ,command=A._today).pack(side=_D);ttk.Button(D,text='‹',style=_AJ,width=2,command=lambda:A._step(-1)).pack(side=_D,padx=(A.S(12),2));ttk.Button(D,text='›',style=_AJ,width=2,command=lambda:A._step(1)).pack(side=_D,padx=(2,A.S(14)));tk.Label(D,textvariable=A.title_var,font=A.f_title,bg=B[_l],fg=B[_G]).pack(side=_D);I=ttk.Menubutton(D,text='⚙  Menu');E=tk.Menu(I,tearoff=_M,font=A.f_ui);E.add_command(label='Open calendar…',command=A._browse_calendar);E.add_command(label='Open timetables and groups…',command=A._browse_config);E.add_command(label='Reload from disk',command=A._load_data);E.add_separator();E.add_command(label='Show calendar as commands…',command=A._show_commands);E.add_command(label='Export timetables to another calendar…',command=A._export_calendar_as);E.add_separator();E.add_command(label='Toggle Dark Mode    Ctrl+D',command=A._toggle_dark_mode);E.add_command(label='Undo last change    Ctrl+Z',command=A._undo_last);I['menu']=E;I.pack(side=_T);K=tk.Frame(D,bg=B[_l]);K.pack(side=_T,padx=A.S(12))
		for L in(_p,_j):ttk.Radiobutton(K,text=L,value=L,variable=A.view,style=_Au).pack(side=_D)
		A.conflicts_btn=ttk.Button(D,text=_Av,command=A._show_conflicts);A.conflicts_btn.pack(side=_T);tk.Frame(C,bg=B[_N],height=1).grid(row=1,column=0,sticky=_z);F=tk.Frame(C,bg=B[_B]);F.grid(row=2,column=0,sticky='nsew');F.rowconfigure(0,weight=1);F.columnconfigure(2,weight=1);A.side=ScrollFrame(F,B[_B]);A.side.configure(width=A.S(256));A.side.grid(row=0,column=0,sticky='ns');A.side.pack_propagate(_M);tk.Frame(F,bg=B[_N],width=1).grid(row=0,column=1,sticky='ns');M=tk.Frame(F,bg=B[_R]);M.grid(row=0,column=2,sticky='nsew');tk.Frame(F,bg=B[_N],width=1).grid(row=0,column=3,sticky='ns');A.inspector=ScrollFrame(F,B[_B]);A.inspector.configure(width=A.S(348));A.inspector.grid(row=0,column=4,sticky='ns');A.inspector.pack_propagate(_M);A._build_sidebar(A.side.body);A._build_grid(M);A._build_inspector();tk.Frame(C,bg=B[_N],height=1).grid(row=3,column=0,sticky=_z);G=tk.Frame(C,bg=B[_B],padx=A.S(14),pady=A.S(6));G.grid(row=4,column=0,sticky=_z);tk.Label(G,text='Quick Command',font=A.f_small,bg=B[_B],fg=B[_I]).pack(side=_D,padx=(0,8));A.cmd_entry=ttk.Entry(G,textvariable=A.cmd_var,font=A.f_ui);A.cmd_entry.pack(side=_D,fill=_C,expand=_K);ttk.Button(G,text='Run',style=_q,command=A._run_command).pack(side=_D,padx=(8,0));ttk.Button(G,text='?',style=_Q,command=A._show_command_help).pack(side=_D,padx=(4,0));A.cmd_entry.bind(_y,lambda _e:A._run_command());A.cmd_entry.bind('<Up>',lambda _e:A._history(-1));A.cmd_entry.bind('<Down>',lambda _e:A._history(1));A.cmd_entry.bind(_B5,lambda _e:A.status_var.set('Type a command (? for examples). Days like “wed” mean the next one from the date you’re viewing.'));tk.Frame(C,bg=B[_N],height=1).grid(row=5,column=0,sticky=_z);J=tk.Frame(C,bg=B[_B],padx=A.S(14),pady=A.S(5));J.grid(row=6,column=0,sticky=_z);tk.Label(J,textvariable=A.status_var,font=A.f_small,bg=B[_B],fg=B[_I]).pack(side=_D);A.files_var=tk.StringVar();tk.Label(J,textvariable=A.files_var,font=A.f_small,bg=B[_B],fg=B[_i]).pack(side=_T)
	def _paint_create_btn(F):B=_get_palette();A=F.create_canvas;A.delete(_v);A.configure(bg=B[_B]);H,C=F.S(136),F.S(44);G=C//2;A.create_oval(2,2,C-2,C-2,fill=B[_L],outline=B[_O]);A.create_oval(H-C+2,2,H-2,C-2,fill=B[_L],outline=B[_O]);A.create_rectangle(G,2,H-G,C-2,fill=B[_L],outline='');A.create_line(G,2,H-G,2,fill=B[_O]);A.create_line(G,C-2,H-G,C-2,fill=B[_O]);E,D,I=F.S(24),C//2,F.S(8);A.create_line(E,D-I,E,D,fill='#EA4335',width=3);A.create_line(E,D,E,D+I,fill='#34A853',width=3);A.create_line(E-I,D,E,D,fill='#FBBC05',width=3);A.create_line(E,D,E+I,D,fill='#4285F4',width=3);A.create_text(F.S(44),D,text='Create',anchor=_E,font=F.f_create,fill=B[_G])
	def _build_sidebar(A,side):D=side;B=_get_palette();C=A.S(14);A.create_canvas=tk.Canvas(D,width=A.S(136),height=A.S(44),bg=B[_B],highlightthickness=0,cursor=_Ap);A.create_canvas.pack(padx=C,pady=(C,A.S(10)),anchor=_E);A._paint_create_btn();A.create_canvas.bind(_AV,lambda _e:A._new_event());A.mini=tk.Canvas(D,bg=B[_B],highlightthickness=0,width=A.S(216),height=A.S(198));A.mini.pack(padx=C,pady=(4,6),anchor=_E);A.mini.bind(_AV,A._mini_click);tk.Frame(D,bg=B[_N],height=1).pack(fill=_C,padx=C,pady=8);E=tk.Frame(D,bg=B[_B]);E.pack(fill=_C,padx=C);tk.Label(E,text='My Timetables',font=A.f_bold,bg=B[_B],fg=B[_G]).pack(side=_D);F=ttk.Menubutton(E,text='+',style=_Q);G=tk.Menu(F,tearoff=_M,font=A.f_ui);G.add_command(label='School template',command=A._add_school_template);G.add_command(label='Blank timetable',command=A._add_blank_timetable);F['menu']=G;F.pack(side=_T);A.tt_rows=tk.Frame(D,bg=B[_B]);A.tt_rows.pack(fill=_C,padx=C,pady=(4,0));ttk.Checkbutton(D,text='Show empty timetable slots',variable=A.show_free).pack(anchor=_E,padx=C,pady=(8,0));ttk.Checkbutton(D,text='Highlight free time gaps',variable=A.show_free_time).pack(anchor=_E,padx=C,pady=(4,0));tk.Frame(D,bg=B[_N],height=1).pack(fill=_C,padx=C,pady=12);E=tk.Frame(D,bg=B[_B]);E.pack(fill=_C,padx=C);tk.Label(E,text='Groups',font=A.f_bold,bg=B[_B],fg=B[_G]).pack(side=_D);ttk.Button(E,text='+',style=_Q,command=A._add_group).pack(side=_T);A.group_rows=tk.Frame(D,bg=B[_B]);A.group_rows.pack(fill=_C,padx=C,pady=(4,0));tk.Frame(D,bg=B[_N],height=1).pack(fill=_C,padx=C,pady=12);A.legend_canvas=tk.Canvas(D,bg=B[_B],highlightthickness=0,width=A.S(216),height=A.S(168));A.legend_canvas.pack(padx=C,pady=(0,C),anchor=_E);A._draw_legend()
	def _draw_legend(A):
		C=_get_palette();D=A.legend_canvas;D.delete(_v);D.configure(bg=C[_B]);B=A.S(4)
		for(E,F)in PRIORITY_LABELS:G,H,I=C[_s][E];D.create_oval(2,B+1,A.S(14),B+A.S(13),fill=G,outline='');D.create_text(A.S(24),B+A.S(7),text=F,anchor=_E,font=A.f_small,fill=C[_I]);B+=A.S(21)
		D.create_rectangle(2,B+1,A.S(14),B+A.S(13),fill=C[_AR],outline=C[_N]);D.create_text(A.S(24),B+A.S(7),text='Break',anchor=_E,font=A.f_small,fill=C[_I]);B+=A.S(21);D.create_rectangle(2,B+1,A.S(14),B+A.S(13),fill=C[_R],outline=C[_O],dash=(2,2));D.create_text(A.S(24),B+A.S(7),text='Empty timetable slot',anchor=_E,font=A.f_small,fill=C[_I]);B+=A.S(21);D.create_rectangle(2,B+1,A.S(14),B+A.S(13),fill=C[_AS],outline='');D.create_text(A.S(24),B+A.S(7),text='Free time',anchor=_E,font=A.f_small,fill=C[_I])
	def _build_grid(A,parent):
		B=parent;C=_get_palette();B.rowconfigure(1,weight=1);B.columnconfigure(0,weight=1);A.head=tk.Canvas(B,bg=C[_R],highlightthickness=2,highlightbackground=C[_R],height=A.S(74));A.head.grid(row=0,column=0,sticky=_z);A.body=tk.Canvas(B,bg=C[_R],highlightthickness=2,highlightbackground=C[_R],highlightcolor=C[_J],takefocus=_K);A.body.grid(row=1,column=0,sticky='nsew');D=ttk.Scrollbar(B,orient=_AW,command=A.body.yview);D.grid(row=1,column=1,sticky='ns');tk.Frame(B,bg=C[_R],width=D.winfo_reqwidth()).grid(row=0,column=1);A.body.configure(yscrollcommand=D.set);tk.Frame(B,bg=C[_N],height=1).grid(row=0,column=0,sticky='sew');A.body.bind(_Ar,lambda _e:A._schedule_redraw());A.body.bind('<ButtonPress-1>',A._on_press);A.body.bind('<B1-Motion>',A._on_drag);A.body.bind('<ButtonRelease-1>',A._on_release);A.body.bind(_Aw,A._on_double);A.body.bind(_B2,lambda e:A.body.yview_scroll(-1 if e.delta>0 else 1,_AX));A.body.bind(_B3,lambda _e:A.body.yview_scroll(-1,_AX));A.body.bind(_B4,lambda _e:A.body.yview_scroll(1,_AX));A.body.bind(_B5,lambda _e:A._grid_focus_in())
		for(E,F)in(('<Up>',(_A4,-1)),('<Down>',(_A4,1)),('<Left>',('hop',-1)),('<Right>',('hop',1))):A.body.bind(E,lambda e,s=F:A._grid_key(s))
		for E in(_y,_Aq):A.body.bind(E,lambda _e:A._grid_activate())
	def _label(B,parent,text):A=_get_palette();return tk.Label(parent,text=text,font=B.f_small,bg=A[_B],fg=A[_I],anchor=_E)
	def _field(C,parent,label,var,values=_A,side=_A,submit=_A):
		E=submit;D=values;F=_get_palette();A=tk.Frame(parent,bg=F[_B]);C._label(A,label).pack(anchor=_E)
		if D:B=ttk.Combobox(A,textvariable=var,values=D,state=_AH,font=C.f_ui)
		else:
			B=ttk.Entry(A,textvariable=var,font=C.f_ui)
			if E:B.bind(_y,lambda _e:E())
		B.pack(fill=_C,pady=(2,0))
		if side:A.pack(side=_D,fill=_C,expand=_K,padx=(0,8)if side==_A5 else 0)
		else:A.pack(fill=_C,pady=(0,10))
		return B
	def _pair(B,parent):A=tk.Frame(parent,bg=_get_palette()[_B]);A.pack(fill=_C,pady=(0,10));return A
	def _message(A,parent,var,color):B=tk.Label(parent,textvariable=var,font=A.f_small,bg=_get_palette()[_B],fg=color,anchor=_E,wraplength=A.S(276),justify=_D);B.pack(fill=_C,pady=(0,6));return B
	def _build_inspector(A):
		c='Description';b='Name';a='Default';Z='Subject';Y='<<ComboboxSelected>>';X='Reuse an existing activity';Q='Delete';P='Color / Priority';K='apply';J='Cancel';C=_get_palette();R=A.S(16);F=A.S(280);d=A.inspector.body;A.panels={}
		for e in(_A6,_A1,'fill',_Z,_AL,_AM):A.panels[e]=tk.Frame(d,bg=C[_B],padx=R,pady=R)
		B=A.panels[_A6];tk.Label(B,text='Event & Slot Details',font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C);tk.Label(B,justify=_D,anchor=_E,wraplength=F,font=A.f_ui,bg=C[_B],fg=C[_I],text='Click + Create or drag across the calendar grid to schedule an event.\n\nClick any existing event, timetable slot, or break to edit it in place.\n\nShortcuts\nN  New event      T  Jump to Today\nW / M  Switch Week / Month view\nCtrl+D  Toggle Dark Mode\nCtrl+Z  Undo last change\nTab + Arrows  Navigate grid by keyboard').pack(fill=_C,pady=(10,0));B=A.panels[_A1];A.ev_title=tk.StringVar(value=_B6);A.ev_name,A.ev_date=tk.StringVar(),tk.StringVar();A.ev_start,A.ev_end=tk.StringVar(),tk.StringVar();A.ev_repeat,A.ev_priority=tk.StringVar(value=_d),tk.StringVar(value=_b);A.ev_until,A.ev_reuse_var=tk.StringVar(),tk.StringVar();A.ev_days={A:tk.BooleanVar()for A in DAYS};A.ev_hint,A.ev_warn,A.ev_error=tk.StringVar(),tk.StringVar(),tk.StringVar();tk.Label(B,textvariable=A.ev_title,font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C,pady=(0,10));A.ev_reuse=A._field(B,X,A.ev_reuse_var,values=['–']);A.ev_reuse.bind(Y,lambda _e:A._reuse_event());A.ev_name_entry=A._field(B,'Title',A.ev_name,submit=lambda:A._save_event());A._field(B,'Date',A.ev_date,submit=lambda:A._save_event());E=A._pair(B);A._field(E,_AZ,A.ev_start,side=_A5,submit=lambda:A._save_event());A._field(E,_Aa,A.ev_end,side=_AN,submit=lambda:A._save_event());A._field(B,'Repeats',A.ev_repeat,values=[_d,_A7,_AO]);A.ev_repeat_box=tk.Frame(B,bg=C[_B]);A.ev_repeat_box.pack(fill=_C);A.ev_days_frame=tk.Frame(A.ev_repeat_box,bg=C[_B]);A._label(A.ev_days_frame,'Repeat on').pack(anchor=_E);G=tk.Frame(A.ev_days_frame,bg=C[_B]);G.pack(fill=_C,pady=(3,0))
		for(H,I)in enumerate(DAYS):ttk.Checkbutton(G,text=DAY_SHORT[H][:2],variable=A.ev_days[I],style=_AK).pack(side=_D,padx=(0,3))
		A.ev_until_frame=tk.Frame(A.ev_repeat_box,bg=C[_B]);A._field(A.ev_until_frame,'Repeat until (optional)',A.ev_until,submit=lambda:A._save_event());A._message(B,A.ev_hint,C[_I]);A._label(B,P).pack(anchor=_E);S=Chips(B,PRIORITY_LABELS,A.ev_priority,A.f_small);S.pack(anchor=_E,pady=(3,14));A._chip_widgets.append(S);A.ev_msgs=tk.Frame(B,bg=C[_B]);A._message(A.ev_msgs,A.ev_warn,C[_AD]);A._message(A.ev_msgs,A.ev_error,C[_n]);A.ev_fill_box=tk.Frame(B,bg=C[_B]);A.ev_fill_box.pack(fill=_C);A.ev_fill_btn=ttk.Button(A.ev_fill_box,text='Fill timetable slots instead',style=_Q,command=A._event_to_fill);D=tk.Frame(B,bg=C[_B]);D.pack(fill=_C,pady=(2,0));ttk.Button(D,text=_Ab,style=_q,command=A._save_event).pack(side=_D);A.ev_delete=ttk.Button(D,text=Q,command=A._delete_event);A.ev_delete.pack(side=_D,padx=6);ttk.Button(D,text=J,style=_Q,command=A._close_panel).pack(side=_T);A.ev_occ_box=tk.Frame(B,bg=C[_B]);A.ev_occ_box.pack(fill=_C);A.ev_occ_frame=tk.Frame(A.ev_occ_box,bg=C[_B]);tk.Frame(A.ev_occ_frame,bg=C[_N],height=1).pack(fill=_C,pady=(14,10));A.ev_occ_title,A.ev_occ_msg=tk.StringVar(),tk.StringVar();A.ev_occ_date,A.ev_occ_start,A.ev_occ_end=tk.StringVar(),tk.StringVar(),tk.StringVar();tk.Label(A.ev_occ_frame,textvariable=A.ev_occ_title,font=A.f_bold,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C,pady=(0,2));tk.Label(A.ev_occ_frame,text='Edit only this single occurrence without changing the series.',font=A.f_small,bg=C[_B],fg=C[_I],anchor=_E,wraplength=F,justify=_D).pack(fill=_C,pady=(0,8));A._field(A.ev_occ_frame,'Move to date',A.ev_occ_date,submit=lambda:A._occurrence(K));E=A._pair(A.ev_occ_frame);A._field(E,_AZ,A.ev_occ_start,side=_A5,submit=lambda:A._occurrence(K));A._field(E,_Aa,A.ev_occ_end,side=_AN,submit=lambda:A._occurrence(K));A._message(A.ev_occ_frame,A.ev_occ_msg,C[_n]);L=tk.Frame(A.ev_occ_frame,bg=C[_B]);L.pack(fill=_C);ttk.Button(L,text='Update this day',command=lambda:A._occurrence(K)).pack(side=_D);ttk.Button(L,text='Cancel this day',style=_AI,command=lambda:A._occurrence(_Ac)).pack(side=_D,padx=6)
		for M in(A.ev_warn,A.ev_error):M.trace_add(_u,lambda*B:A._sync_event_messages())
		A.ev_repeat.trace_add(_u,lambda*B:(A._sync_repeat_fields(),A._update_hint()));A.ev_date.trace_add(_u,lambda*B:A._update_hint())
		for M in A.ev_days.values():M.trace_add(_u,lambda*B:A._update_hint())
		B=A.panels['fill'];A.fl_summary,A.fl_error=tk.StringVar(),tk.StringVar();A.fl_name,A.fl_priority=tk.StringVar(),tk.StringVar(value='');A.fl_reuse_var,A.fl_group_var=tk.StringVar(),tk.StringVar(value=_A8);A._fill_group_choice={_A8:''};tk.Label(B,text='Fill timetable slots',font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C);tk.Label(B,textvariable=A.fl_summary,font=A.f_small,bg=C[_B],fg=C[_I],anchor=_E,wraplength=F,justify=_D).pack(fill=_C,pady=(2,12));A.fl_reuse=A._field(B,X,A.fl_reuse_var,values=['–']);A.fl_reuse.bind(Y,lambda _e:A._reuse_fill());A.fl_name_entry=A._field(B,Z,A.fl_name,submit=lambda:A._save_fill());A._label(B,P).pack(anchor=_E);T=Chips(B,[('',a)]+PRIORITY_LABELS,A.fl_priority,A.f_small,use_default=_K);T.pack(anchor=_E,pady=(3,14));A._chip_widgets.append(T);A.fl_group=A._field(B,'Group (optional)',A.fl_group_var,values=[_A8]);A._message(B,A.fl_error,C[_n]);D=tk.Frame(B,bg=C[_B]);D.pack(fill=_C);ttk.Button(D,text='Fill slots',style=_q,command=A._save_fill).pack(side=_D);ttk.Button(D,text=J,style=_Q,command=A._close_panel).pack(side=_T);ttk.Button(B,text='Create standalone event instead',style=_Q,command=A._fill_to_event).pack(anchor=_E,pady=(10,0));B=A.panels[_Z];A.sl_title,A.sl_sub=tk.StringVar(),tk.StringVar();A.sl_name,A.sl_start,A.sl_end=tk.StringVar(),tk.StringVar(),tk.StringVar();A.sl_priority=tk.StringVar(value='');A.sl_warn,A.sl_error=tk.StringVar(),tk.StringVar();tk.Label(B,textvariable=A.sl_title,font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E,wraplength=F,justify=_D).pack(fill=_C);tk.Label(B,textvariable=A.sl_sub,font=A.f_small,bg=C[_B],fg=C[_I],anchor=_E).pack(fill=_C,pady=(0,12));A.sl_name_entry=A._field(B,Z,A.sl_name,submit=lambda:A._save_slot());E=A._pair(B);A._field(E,_AZ,A.sl_start,side=_A5,submit=lambda:A._save_slot());A._field(E,_Aa,A.sl_end,side=_AN,submit=lambda:A._save_slot());A._label(B,P).pack(anchor=_E);U=Chips(B,[('',a)]+PRIORITY_LABELS,A.sl_priority,A.f_small,use_default=_K);U.pack(anchor=_E,pady=(3,14));A._chip_widgets.append(U);A._label(B,'Groups').pack(anchor=_E,pady=(0,3));A.sl_groups_box=tk.Frame(B,bg=C[_B]);A.sl_groups_box.pack(fill=_C);N=tk.Frame(B,bg=C[_B]);N.pack(fill=_C,pady=(4,10));A.sl_group_var=tk.StringVar();A.sl_group_combo=ttk.Combobox(N,textvariable=A.sl_group_var,state=_AH,font=A.f_small);A.sl_group_combo.pack(side=_D,fill=_C,expand=_K);ttk.Button(N,text='Add',style=_Q,command=A._slot_add_group).pack(side=_D,padx=(6,0));A._label(B,'Copy subject to other days (same slot)').pack(anchor=_E);A.sl_copy_days={A:tk.BooleanVar()for A in DAYS};V=tk.Frame(B,bg=C[_B]);V.pack(fill=_C,pady=(3,4))
		for(H,I)in enumerate(DAYS):ttk.Checkbutton(V,text=DAY_SHORT[H][:2],variable=A.sl_copy_days[I],style=_AK).pack(side=_D,padx=(0,3))
		ttk.Button(B,text='Copy to selected days',style=_Q,command=A._copy_slot_to_days).pack(anchor=_E,pady=(0,10));A._message(B,A.sl_warn,C[_AD]);A._message(B,A.sl_error,C[_n]);D=tk.Frame(B,bg=C[_B]);D.pack(fill=_C);ttk.Button(D,text='Save slot',style=_q,command=A._save_slot).pack(side=_D);A.sl_clear=ttk.Button(D,text='Clear',command=A._clear_slot);A.sl_clear.pack(side=_D,padx=6);ttk.Button(D,text=J,style=_Q,command=A._close_panel).pack(side=_T);ttk.Button(B,text='Edit timetable rules',style=_Q,command=A._open_timetable_from_slot).pack(anchor=_E,pady=(10,0));B=A.panels[_AL];A.tt_title=tk.StringVar(value='Timetable');A.tt_name,A.tt_id_var=tk.StringVar(),tk.StringVar();A.tt_desc,A.tt_place=tk.StringVar(),tk.StringVar();A.tt_start,A.tt_end,A.tt_period=tk.StringVar(),tk.StringVar(),tk.StringVar();A.tt_days={A:tk.BooleanVar()for A in DAYS};A.tt_warn,A.tt_error=tk.StringVar(),tk.StringVar();tk.Label(B,textvariable=A.tt_title,font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C,pady=(0,10));A.tt_name_entry=A._field(B,b,A.tt_name,submit=lambda:A._save_timetable());A._field(B,'ID',A.tt_id_var,submit=lambda:A._save_timetable());A._field(B,c,A.tt_desc,submit=lambda:A._save_timetable());A._field(B,'Place tag',A.tt_place,submit=lambda:A._save_timetable());A._label(B,'Active days').pack(anchor=_E);G=tk.Frame(B,bg=C[_B]);G.pack(fill=_C,pady=(3,10))
		for(H,I)in enumerate(DAYS):ttk.Checkbutton(G,text=DAY_SHORT[H][:2],variable=A.tt_days[I],style=_AK).pack(side=_D,padx=(0,3))
		E=A._pair(B);A._field(E,'Day starts',A.tt_start,side=_A5,submit=lambda:A._save_timetable());A._field(E,'Day ends',A.tt_end,side=_AN,submit=lambda:A._save_timetable());A._field(B,'Slot length (minutes)',A.tt_period,submit=lambda:A._save_timetable());O=tk.Frame(B,bg=C[_B]);O.pack(fill=_C,pady=(4,4));tk.Label(O,text='Breaks',font=A.f_bold,bg=C[_B],fg=C[_G]).pack(side=_D);ttk.Button(O,text='+ Add break',style=_Q,command=lambda:A._add_break_row()).pack(side=_T);A.tt_breaks_box=tk.Frame(B,bg=C[_B]);A.tt_breaks_box.pack(fill=_C);A._message(B,A.tt_warn,C[_AD]);A._message(B,A.tt_error,C[_n]);D=tk.Frame(B,bg=C[_B]);D.pack(fill=_C);ttk.Button(D,text=_Ab,style=_q,command=A._save_timetable).pack(side=_D);ttk.Button(D,text=Q,style=_AI,command=A._delete_timetable).pack(side=_D,padx=6);ttk.Button(D,text=J,style=_Q,command=A._close_panel).pack(side=_T);B=A.panels[_AM];A.gp_name,A.gp_id_var,A.gp_desc=tk.StringVar(),tk.StringVar(),tk.StringVar();A.gp_error=tk.StringVar();tk.Label(B,text='Group',font=A.f_head,bg=C[_B],fg=C[_G],anchor=_E).pack(fill=_C,pady=(0,4));tk.Label(B,text='Groups label related timetable slots without altering scheduling rules.',font=A.f_small,bg=C[_B],fg=C[_I],anchor=_E,wraplength=F,justify=_D).pack(fill=_C,pady=(0,10));A.gp_name_entry=A._field(B,b,A.gp_name,submit=lambda:A._save_group());A._field(B,'ID',A.gp_id_var,submit=lambda:A._save_group());A._field(B,c,A.gp_desc,submit=lambda:A._save_group());A.gp_members_lbl=A._label(B,'Members');A.gp_members_lbl.pack(anchor=_E);W=tk.Frame(B,bg=C[_B]);W.pack(fill=_C,pady=(2,4));A.gp_members=tk.Listbox(W,height=7,exportselection=_M,font=A.f_small,activestyle='dotbox',bg=C[_L],fg=C[_G],relief=_AY,highlightthickness=1,highlightbackground=C[_O],highlightcolor=C[_J],selectbackground=C[_J],selectforeground=_c if DARK_MODE else _W);A.gp_members.pack(side=_D,fill=_C,expand=_K);A.gp_members.bind(_Aw,lambda _e:A._jump_to_member());A.gp_members.bind(_y,lambda _e:A._jump_to_member());tk.Label(B,text='Double-click or press Enter on a member to highlight it on the grid.',font=A.f_small,bg=C[_B],fg=C[_i],anchor=_E,wraplength=F,justify=_D).pack(fill=_C,pady=(0,10));A._message(B,A.gp_error,C[_n]);D=tk.Frame(B,bg=C[_B]);D.pack(fill=_C);ttk.Button(D,text=_Ab,style=_q,command=A._save_group).pack(side=_D);ttk.Button(D,text=Q,style=_AI,command=A._delete_group).pack(side=_D,padx=6);ttk.Button(D,text=J,style=_Q,command=A._close_panel).pack(side=_T);A._show_panel(_A6)
	def _show_panel(A,name):
		for B in A.panels.values():B.pack_forget()
		A.panels[name].pack(fill=_A3,expand=_K);A.inspector.to_top()
	def _close_panel(A):A.sel_key=_A;A.draft=_A;A.edit_rule_id=_A;A.slot_ctx=_A;A.tt_id=_A;A.group_sel=_A;A._show_panel(_A6);A._refresh_sidebar();A._redraw()
	def _sync_event_messages(A):
		A.ev_msgs.pack_forget()
		if A.ev_warn.get()or A.ev_error.get():A.ev_msgs.pack(fill=_C,before=A.ev_fill_box)
	def _sync_repeat_fields(A):
		for C in(A.ev_days_frame,A.ev_until_frame):C.pack_forget()
		B=A.ev_repeat.get()
		if B==_A7:A.ev_days_frame.pack(fill=_C,pady=(0,10))
		if B!=_d:A.ev_until_frame.pack(fill=_C,pady=(0,2))
	def _update_hint(A):
		try:C=parse_date(A.ev_date.get())
		except ValueError:A.ev_hint.set('');return
		F=A.ev_repeat.get();D=[DAY_LONG[B]for(B,C)in enumerate(DAYS)if A.ev_days[C].get()];B=A.draft;G=bool(B and B[0]!=B[1]and not A.edit_rule_id);E={_d:f"One event on each of {(B[1]-B[0]).days+1} days, {DAY_SHORT[B[0].weekday()]} to {DAY_SHORT[B[1].weekday()]}."if G else f"Only on {DAY_LONG[C.weekday()]}, {C.day} {month_calendar.month_abbr[C.month]}.",_A7:'Every '+(', '.join(D[:-1])+' and '+D[-1]if len(D)>1 else D[0])+'.'if D else'Pick at least one day.',_AO:'Every day.'}.get(F,'')
		if F!=_d and not A.edit_rule_id:
			E+=f" Starting {C.day} {month_calendar.month_abbr[C.month]}."
			if A.ev_fill_btn.winfo_ismapped():E+=' For a recurring class slot, fill the timetable instead.'
		A.ev_hint.set(E)
	def _bind_keys(A):
		B=A.root;B.bind('<Control-z>',lambda _e:A._undo_last());B.bind('<Control-d>',lambda _e:A._toggle_dark_mode());B.bind('<Control-n>',lambda _e:A._new_event());B.bind(_Ax,A._escape);B.bind('<Control-k>',lambda _e:(A.cmd_entry.focus_set(),_V)[1])
		for(C,D)in[('<Left>',lambda:A._step(-1)),('<Right>',lambda:A._step(1)),('<Prior>',lambda:A._step(-1)),('<Next>',lambda:A._step(1)),('t',A._today),('n',A._new_event),('slash',A.cmd_entry.focus_set),(_E,lambda:A.view.set(_p)),('m',lambda:A.view.set(_j)),('<Delete>',A._delete_selected)]:B.bind(C,lambda e,f=D:_A if A._typing(e)else f())
	def _typing(A,event):return event.widget.winfo_class()in('Entry',_As,_At,'Text','Listbox')
	def _escape(A,_event=_A):A._close_panel();A.body.focus_set()
	def _read_config(A):
		if not A.config_path.exists():return empty_config(),_M
		D=load_config(A.config_path)
		try:B=json.loads(A.config_path.read_text(encoding='utf-8')).get('version')==1
		except(OSError,ValueError,AttributeError):B=_M
		if B:
			C=A.config_path.with_name(f"{A.config_path.stem}.v1-backup{A.config_path.suffix}")
			if not C.exists():shutil.copy2(A.config_path,C)
		return D,B
	@staticmethod
	def _reconcile(state,config):
		B=config;A=state
		if not B[_P]:return A
		C=A.copy();apply_timetables(B,C);return C
	def _load_data(A):
		try:C=CalendarState.load(A.calendar_path)if A.calendar_path.exists()else CalendarState();D,F=A._read_config();E=A._reconcile(C,D)
		except Exception as G:A.status_var.set(f"Couldn’t load: {G}");return
		H=E.to_dict()!=C.to_dict();A.state,A.config=E,D;A._undo.clear();A.root.title(f"Calendar — {A.calendar_path.name}");A.files_var.set(f"{A.calendar_path.name}  ·  {A.config_path.name}");B=f"Loaded {A.calendar_path.name} and {A.config_path.name}"
		if F:B+=f"  ·  upgraded from v1 (backup: {A.config_path.stem}.v1-backup{A.config_path.suffix})"
		elif H:B+='  ·  timetable entries refreshed; saved on your next change'
		A.status_var.set(B);A._close_panel()
	def _browse_calendar(A):
		B=filedialog.askopenfilename(title='Open calendar',filetypes=[(_B7,_Ay),(_Ad,'*.*')])
		if B:A.calendar_path=Path(B);A._load_data()
	def _browse_config(A):
		B=filedialog.askopenfilename(title='Open timetables and groups',filetypes=[('JSON',_Ay),(_Ad,'*.*')])
		if B:A.config_path=Path(B);A._load_data()
	def _export_calendar_as(A):
		B=filedialog.asksaveasfilename(title='Export timetables into a calendar file',defaultextension='.json',filetypes=[(_B7,_Ay),(_Ad,'*.*')],initialfile=A.calendar_path.name)
		if not B:return
		try:C=export_to_calendar(A.config,B)
		except Exception as D:messagebox.showerror('Export failed',str(D));return
		A.status_var.set(f"Exported {C} timetable rules into {Path(B).name}.")
	def _text_window(A,title,intro,text):
		F=text;C=_get_palette();B=tk.Toplevel(A.root);B.title(title);B.geometry(f"{A.S(820)}x{A.S(520)}");B.configure(bg=C[_B]);B.transient(A.root);tk.Label(B,text=intro,font=A.f_small,bg=C[_B],fg=C[_I],anchor=_E,justify=_D,wraplength=A.S(780)).pack(fill=_C,padx=A.S(14),pady=(A.S(12),6));G=tk.Frame(B,bg=C[_B]);G.pack(fill=_A3,expand=_K,padx=A.S(14));D=tk.Text(G,wrap='none',font=tkfont.nametofont('TkFixedFont'),bg=C[_L],fg=C[_G],relief=_AY,highlightthickness=1,highlightbackground=C[_O],highlightcolor=C[_J],padx=8,pady=6);H=ttk.Scrollbar(G,orient=_AW,command=D.yview);D.configure(yscrollcommand=H.set);H.pack(side=_T,fill='y');D.pack(side=_D,fill=_A3,expand=_K);D.insert('1.0',F);D.configure(state=_Az)
		def I():A.root.clipboard_clear();A.root.clipboard_append(F);A.status_var.set('Copied to the clipboard.')
		def J():
			C=filedialog.asksaveasfilename(parent=B,title=_Ab,defaultextension='.txt',filetypes=[('Text','*.txt'),('PowerShell','*.ps1'),(_Ad,'*.*')])
			if C:Path(C).write_text(F,encoding='utf-8');A.status_var.set(f"Saved {Path(C).name}.")
		E=tk.Frame(B,bg=C[_B]);E.pack(fill=_C,padx=A.S(14),pady=A.S(10));ttk.Button(E,text='Copy all',style=_q,command=I).pack(side=_D);ttk.Button(E,text='Save as…',command=J).pack(side=_D,padx=6);ttk.Button(E,text='Close',style=_Q,command=B.destroy).pack(side=_T);B.bind(_Ax,lambda _e:B.destroy());D.focus_set();return B
	def _show_commands(A):
		B='Calendar as commands'
		try:C=export_commands(A.calendar_path)
		except Exception as D:messagebox.showerror(B,f"Couldn’t read {A.calendar_path.name}:\n{D}");return
		A._text_window(B,'Run these to rebuild the calendar. Timetable slots live in the timetable configuration file.',C)
	def _show_command_help(A):A._text_window('Commands','These run exactly as they do on the command line. Days like “wed” mean the next one from the date you are viewing.',COMMAND_HELP)
	def _history(A,step):
		if not A._cmd_history:return _V
		A._cmd_pos=max(0,min(len(A._cmd_history),A._cmd_pos+step));A.cmd_var.set(A._cmd_history[A._cmd_pos]if A._cmd_pos<len(A._cmd_history)else'');A.cmd_entry.icursor(tk.END);return _V
	def _run_command(A):
		E='Command result';C=A.cmd_var.get().strip()
		if not C:return
		if not A._cmd_history or A._cmd_history[-1]!=C:A._cmd_history.append(C)
		A._cmd_pos=len(A._cmd_history);B=run_command(C,A.state,A.anchor);D=(B.text.splitlines()or[''])[0]
		if B.changed:
			F=B.state
			if F is _A:return
			def H(_config,state):state.document=F.document
			try:A._commit(H,f"Command: {C}",timetables=_M)
			except Exception as I:A.status_var.set(f"That command was valid but couldn’t be saved: {I}");return
			G=''
			try:log_change(B.action,activities=[B.activity_id],details=f"gui command: {C}",log_path=A.calendar_path.with_name('cal_changes.jsonl'))
			except OSError:G='  (the change log couldn’t be written)'
			A.cmd_var.set('');A._close_panel();J,K=A._range()
			if B.focus and not J<=B.focus<=K:A._set_anchor(B.focus)
			A._saved(D);A.status_var.set(A.status_var.get()+G)
			if len(B.text.splitlines())>1:A._text_window(E,C,B.text)
		elif B.ok:
			if'\n'in B.text or len(B.text)>90:A._text_window(E,C,B.text)
			A.status_var.set(D[:140])
		else:
			A.status_var.set(D)
			if'\n'in B.text:A._text_window(E,C,B.text)
	def _show_conflicts(A):
		L='overlap_start';B=_get_palette();E=A._conflicts;C=tk.Toplevel(A.root);C.title(_Av);C.geometry(f"{A.S(640)}x{A.S(380)}");C.configure(bg=B[_B]);C.transient(A.root);J='this month'if A.view.get()==_j else'this week';tk.Label(C,text=f"{len(E)} overlap{_w if len(E)!=1 else""} {J}. Double-click one to show it."if E else f"No conflicts {J}.",font=A.f_ui,bg=B[_B],fg=B[_G],anchor=_E).pack(fill=_C,padx=A.S(14),pady=(A.S(12),6));G=tk.Frame(C,bg=B[_B]);G.pack(fill=_A3,expand=_K,padx=A.S(14));D=tk.Listbox(G,font=A.f_ui,bg=B[_L],fg=B[_G],relief=_AY,highlightthickness=1,highlightbackground=B[_O],highlightcolor=B[_J],selectbackground=B[_J],selectforeground=_c if DARK_MODE else _W,activestyle='dotbox');K=ttk.Scrollbar(G,orient=_AW,command=D.yview);D.configure(yscrollcommand=K.set);K.pack(side=_T,fill='y');D.pack(side=_D,fill=_A3,expand=_K)
		for F in E:M=datetime.fromisoformat(F[L]);N=datetime.fromisoformat(F['overlap_end']);D.insert(tk.END,f"{M:%a %d %b  %H:%M}–{N:%H:%M}   {F[_D][_H]}  ×  {F[_T][_H]}")
		def H(_event=_A):
			B=D.curselection()
			if B:A._set_anchor(datetime.fromisoformat(E[B[0]][L]).date())
		D.bind(_Aw,H);D.bind(_y,H);I=tk.Frame(C,bg=B[_B]);I.pack(fill=_C,padx=A.S(14),pady=A.S(10));ttk.Button(I,text='Show on grid',style=_q,command=H).pack(side=_D);ttk.Button(I,text='Close',style=_Q,command=C.destroy).pack(side=_T);C.bind(_Ax,lambda _e:C.destroy());D.focus_set()
		if E:D.selection_set(0)
	def _workspace(A):
		import os;B=[A.calendar_path.resolve().parent,A.config_path.resolve().parent]
		try:return Path(os.path.commonpath([str(A)for A in B]))
		except ValueError:return B[1]
	def _write(C,config,state,what):
		E=state;D=config;A=CoordinatedStore(C._workspace());A.begin(description=what)
		try:
			if E is not _A:B=C.calendar_path.resolve();B.parent.mkdir(parents=_K,exist_ok=_K);A.stage(B,json.dumps(E.to_dict(),indent=2)+'\n',as_json=_M)
			if D is not _A:B=C.config_path.resolve();B.parent.mkdir(parents=_K,exist_ok=_K);A.stage(B,json.dumps(D,ensure_ascii=_M,indent=2)+'\n',as_json=_M)
			A.commit()
		except BaseException:
			if A.is_active():A.rollback()
			raise
	def _commit(A,mutate,what,*,timetables=_K):
		D=timetables;B,C=copy.deepcopy(A.config),A.state.copy();E=mutate(B,C)
		if D:validate_config(B);apply_timetables(B,C)
		C.validate();A._write(B if D else _A,C,what);A._undo.append((A.state,A.config));del A._undo[:-30];A.state,A.config=C,B;A._refresh_sidebar();return E
	def _saved(A,what):A.status_var.set(f"{what}  ·  Saved {datetime.now():%H:%M}  ·  Ctrl+Z to undo")
	def _undo_last(A):
		if not A._undo:A.status_var.set('Nothing to undo.');return
		B,C=A._undo[-1]
		try:A._write(C,B,'undo')
		except Exception as D:A.status_var.set(f"Couldn’t save the undo: {D}");return
		A._undo.pop();A.state,A.config=B,C;A._close_panel();A.status_var.set(f"Undone  ·  Saved {datetime.now():%H:%M}")
	def _range(A):
		if A.view.get()==_j:B=A.anchor.replace(day=1);return B,A.anchor.replace(day=month_calendar.monthrange(A.anchor.year,A.anchor.month)[1])
		B=week_start(A.anchor);return B,B+timedelta(days=6)
	def _set_anchor(A,day):A.anchor=day;A.mini_month=day.replace(day=1);A._redraw()
	def _step(A,direction):
		C=direction
		if A.view.get()==_j:B=A.anchor.month-1+C;D,B=A.anchor.year+B//12,B%12+1;E=month_calendar.monthrange(D,B)[1];A._set_anchor(date(D,B,min(A.anchor.day,E)))
		else:A._set_anchor(A.anchor+timedelta(days=7*C))
	def _today(A):A._set_anchor(date.today())
	def _on_view_change(A):
		A.hits.clear();A._redraw()
		if A.root.focus_get()is A.body:A._grid_focus_in()
	def _title_text(D):
		B,A=D._range();C=month_calendar.month_abbr
		if D.view.get()==_j:return f"{month_calendar.month_name[B.month]} {B.year}"
		if B.year!=A.year:return f"{C[B.month]} {B.year} – {C[A.month]} {A.year}"
		if B.month!=A.month:return f"{C[B.month]} – {C[A.month]} {A.year}"
		return f"{month_calendar.month_name[A.month]} {A.year}"
	def _group(A,group_id,config=_A):return next((A for A in(config or A.config)[_X]if A[_F]==group_id),_A)
	def _tt(A,tid,config=_A):return next((A for A in(config or A.config)[_P]if A[_F]==tid),_A)
	def _group_name(C,group_id):A=group_id;B=C._group(A);return B[_H]if B else A
	def _parse_generated(A,rule_id,config=_A,weekday=_A):return lookup_generated_block(rule_id,config or A.config,weekday)
	def _collect(D,start,end):
		J=start;F=[];P={A.id:A for A in D.state.activities}
		for B in ScheduleResolver(D.state.document).build_actual_schedule(J,end):
			A=P.get(B.activity_id)if B.activity_id else _A
			if A is _A:A=next((A for A in D.state.activities if A.name==B.name),_A)
			K=D._parse_generated(A.id,weekday=DAYS[B.start.weekday()])if A else _A
			if K:
				C,G,Q=K
				if Q is not _A:continue
				if G is not _A:I=A.priority.value if isinstance(A,(FixedActivity,FlexibleActivity))else _b;F.append(Block(_Z,B.start,B.end,G[_H],G.get(_a)or I,A,C,G,int(G.get(_S)or 0)));continue
			I=A.priority.value if isinstance(A,(FixedActivity,FlexibleActivity))else _b;F.append(Block(_A9,B.start,B.end,B.name,I,A))
		H=J
		while H<=end:
			L=DAYS[H.weekday()];M=datetime.combine(H,datetime.min.time())
			for C in D.config[_P]:
				if L not in C.get(_o,[]):continue
				try:R=slot_layout(C)
				except(KeyError,ValueError):continue
				for E in R:
					N,O=M+timedelta(minutes=E[_g]),M+timedelta(minutes=E[_h])
					if E[_AT]==_V:F.append(Block(_V,N,O,E[_H],_b,tt=C))
					elif D.show_free.get():
						S=any(A.get(_e)==L and int(A.get(_S,0))==E[_S]for A in C.get(_Y,[]))
						if not S:F.append(Block(_AA,N,O,'Free slot',_b,tt=C,period=E[_S]))
			H+=timedelta(days=1)
		return F
	def _overlap_note(E,day,s,e,ignore_rule_id):
		D=ignore_rule_id;C=day;B=[]
		for A in E._collect(C,C):
			if A.kind not in(_A9,_Z)or A.start.date()!=C:continue
			if D and A.rule is not _A and A.rule.id==D:continue
			if A.start_min<e and s<A.end_min:B.append(f"{A.name} {_clock(A.start_min)}–{_clock(A.end_min)}")
		if not B:return''
		F=f" and {len(B)-3} more"if len(B)>3 else'';return'Overlaps '+'; '.join(B[:3])+F+'.'
	def _schedule_redraw(A):
		if A._redraw_job:A.root.after_cancel(A._redraw_job)
		A._redraw_job=A.root.after(30,A._redraw)
	def _canvas_width(B,canvas):A=canvas;return max(A.winfo_width()-2*int(float(A.cget('highlightthickness'))),400)
	def _redraw(A):
		A._redraw_job=_A;A.title_var.set(A._title_text());B,C=A._range()
		if A.view.get()==_j:E=week_start(B);F=week_start(C)+timedelta(days=6);A.blocks=A._collect(E,F)
		else:A.blocks=A._collect(B,C)
		try:A._conflicts=conflicts_in_schedule(A.state,B,C)
		except Exception:A._conflicts=[]
		D=len(A._conflicts);A.conflicts_btn.configure(text=f"Conflicts ({D})"if D else _Av);A._repaint();A._draw_mini()
	def _repaint(A):
		A.hits=[];A.handle=_A
		if A.view.get()==_j:A.head.configure(height=A.S(34));A._draw_month()
		else:A.head.configure(height=A.S(74));A._draw_week()
	def _fit(C,text,font,width):
		B=width;A=text
		if B<=0:return''
		if font.measure(A)<=B:return A
		while A and font.measure(A+'…')>B:A=A[:-1]
		return A+'…'if A else''
	def _lanes(J,blocks):
		E=blocks;E=sorted(E,key=lambda b:(b.start,-(b.end-b.start).total_seconds()));F=[];D=[];A=[];C=_A
		for B in E:
			if C is not _A and B.start>=C:F+=[(B,C,len(A))for(B,C)in D];D,A,C=[],[],_A
			for(G,I)in enumerate(A):
				if B.start>=I:H,A[G]=G,B.end;break
			else:H=len(A);A.append(B.end)
			D.append((B,H));C=max(C or B.end,B.end)
		F+=[(B,C,len(A))for(B,C)in D];return F
	def _draw_week(A):
		D=_get_palette();C=A.S;E,Q=A.body,A.head;E.delete(_v);Q.delete(_v);S=A._canvas_width(E);H=C(60);F=(S-H)/7;p,z=A._range();O=date.today();L=[p+timedelta(days=A)for A in range(7)];q=min([6]+[A.start_min//60 for A in A.blocks]);r=max([22]+[(A.end_min+59)//60 for A in A.blocks]);A.hour_range=max(0,q),min(24,r);T=C(52);R=C(12);U=(A.hour_range[1]-A.hour_range[0])*T
		def G(minute):return R+(minute-A.hour_range[0]*60)/60*T
		E.configure(scrollregion=(0,0,S,U+R*2))
		for(M,N)in enumerate(L):
			B=H+M*F
			if N==O:E.create_rectangle(B,0,B+F,U+R*2,fill=D[_AQ],outline='')
			E.create_line(B,0,B,U+R*2,fill=D[_N])
		for Y in range(A.hour_range[0],A.hour_range[1]+1):
			J=G(Y*60);E.create_line(H,J,S,J,fill=D[_N])
			if Y<A.hour_range[1]:E.create_line(H,J+T/2,S,J+T/2,fill=D[_N],dash=(1,4))
			E.create_text(H-C(10),J,text=f"{Y:02d}:00",anchor='e',font=A.f_hour,fill=D[_i])
		for(M,N)in enumerate(L):
			B=H+M*F;V=B+F/2;Q.create_text(V,C(16),text=DAY_SHORT[M],anchor='center',font=A.f_hour,fill=D[_J]if N==O else D[_I]);W=C(18);Z=C(46)
			if N==O:Q.create_oval(V-W,Z-W,V+W,Z+W,fill=D[_J],outline='')
			Q.create_text(V,Z,text=str(N.day),font=A.f_num,fill=(_c if DARK_MODE else _W)if N==O else D[_G]);Q.create_line(B,C(54),B,C(74),fill=D[_N])
		if A.show_free_time.get():A._draw_free_time(E,L,H,F,G)
		P={A:[]for A in L}
		for I in A.blocks:
			if I.start.date()in P:P[I.start.date()].append(I)
		K=C(3)
		for(M,N)in enumerate(L):
			B=H+M*F;f=P[N]
			for I in[A for A in f if A.kind in(_V,_AA)]:A._draw_block(E,I,B+K,G(I.start_min),B+F-K,G(I.end_min))
			s=A._lanes([A for A in f if A.kind in(_A9,_Z)])
			for(I,g,a)in s:h=F-2*K;t=B+K+h*g/a;u=B+K+h*(g+1)/a-(C(2)if a>1 else 0);A._draw_block(E,I,t,G(I.start_min),u,max(G(I.end_min),G(I.start_min)+C(20)))
		if A.draft:
			i,j,b,k=A.draft
			if i in P and j in P:
				c,d=L.index(i),L.index(j);B,v=H+c*F,H+(d+1)*F;E.create_rectangle(B+K,G(b),v-K,G(k),fill=D[_A0],outline=D[_J],width=2);e=f"{_clock(b)}–{_clock(k)}"
				if d>c:e=f"{DAY_SHORT[c]}–{DAY_SHORT[d]}  {e}"
				E.create_text(B+C(10),G(b)+C(4),anchor=_m,font=A.f_block,fill=D[_J],text=e)
		if A._fill_preview:
			w,x,l,m,y=A._fill_preview;X={A[_S]:A for A in A._layout_slots(y)}
			if l in X and m in X:E.create_rectangle(H+w*F+K,G(X[l][_g]),H+(x+1)*F-K,G(X[m][_h]),outline=D[_J],width=2,dash=(5,3))
		if O in P:
			n=datetime.now();o=n.hour*60+n.minute
			if A.hour_range[0]*60<=o<=A.hour_range[1]*60:M=L.index(O);B=H+M*F;J=G(o);E.create_line(B,J,B+F,J,fill=D[_AP],width=2);E.create_oval(B-C(5),J-C(5),B+C(5),J+C(5),fill=D[_AP],outline='')
		A._first_view_scroll(G,U+R*2)
	def _first_view_scroll(A,y_of,total):
		if getattr(A,'_scrolled',_M):return
		A._scrolled=_K;B=datetime.now();C=max(A.hour_range[0]*60,360)
		if A.hour_range[0]*60<=B.hour*60<=A.hour_range[1]*60:C=max(A.hour_range[0]*60,B.hour*60-60)
		A.body.yview_moveto(max(.0,(y_of(C)-A.S(10))/total))
	def _block_colors(B,b):A=_get_palette();return A[_s].get(b.priority,A[_s][_b])
	def _draw_block(A,c,b,x0,y0,x1,y1):
		G=x1;F=y1;D=y0;C=x0;E=_get_palette();B=A.S;L,N,M=A._block_colors(b);H=A.sel_key==b.key
		if b.kind==_V:
			c.create_rectangle(C,D,G,F,fill=E[_AR],outline=E[_N])
			if F-D>B(16):c.create_text(C+B(8),D+B(3),anchor=_m,text=A._fit(b.name,A.f_small,int(G-C-B(12))),font=A.f_small,fill=E[_I])
		elif b.kind==_AA:
			c.create_rectangle(C,D,G,F,fill=E[_R],outline=E[_J]if H else E[_O],dash=()if H else(3,3),width=2 if H else 1)
			if F-D>B(18):c.create_text(C+B(8),D+B(3),anchor=_m,text=A._fit(f"Slot {b.period}",A.f_small,int(G-C-B(12))),font=A.f_small,fill=E[_i])
		elif b.kind==_Z:
			c.create_rectangle(C,D,G,F,fill=E[_L],outline=E[_J]if H else E[_N],width=2 if H else 1);c.create_rectangle(C,D,C+B(4),F,fill=L,outline='');J=int(G-C-B(16));c.create_text(C+B(10),D+B(3),anchor=_m,text=A._fit(b.name,A.f_block,J),font=A.f_block,fill=E[_G])
			if F-D>=B(38):
				I=f"{_clock(b.start_min)}–{_clock(b.end_min)}"
				if b.priority!=_b:I=f"{PRIORITY_LABEL.get(b.priority,b.priority)} · {I}"
				c.create_text(C+B(10),D+B(19),anchor=_m,font=A.f_small,fill=E[_I],text=A._fit(I,A.f_small,J))
			if H and b.tt is not _A:K=B(9);c.create_rectangle(G-K-1,F-K-1,G-1,F-1,fill=E[_J],outline=E[_L]);A.handle=G-K-3,F-K-3,G+1,F+1,b
			if F-D>=B(54)and b.act and b.act.get(_k):O=', '.join(A._group_name(B)for B in b.act[_k]);c.create_text(C+B(10),D+B(34),anchor=_m,font=A.f_small,fill=E[_I],text=A._fit(O,A.f_small,J))
		else:
			c.create_rectangle(C,D,G,F,fill=L,outline=E[_G]if H else N,width=2 if H else 1);J=int(G-C-B(14));c.create_text(C+B(8),D+B(3),anchor=_m,text=A._fit(b.name,A.f_block,J),font=A.f_block,fill=M)
			if F-D>=B(38):
				I=f"{_clock(b.start_min)}–{_clock(b.end_min)}"
				if b.priority!=_b:I=f"{PRIORITY_LABEL.get(b.priority,b.priority)} · {I}"
				c.create_text(C+B(8),D+B(19),anchor=_m,font=A.f_small,fill=M,text=A._fit(I,A.f_small,J))
		A.hits.append((C,D,G,F,b))
	def _draw_month(B):
		D=_get_palette();A=B.S;E,O=B.body,B.head;E.delete(_v);O.delete(_v);R=B._canvas_width(E);W=max(E.winfo_height()-4,300);E.configure(scrollregion=(0,0,R,W));X=month_calendar.Calendar(0).monthdatescalendar(B.anchor.year,B.anchor.month);F=R/7;J=W/len(X);S=date.today()
		for(M,b)in enumerate(DAY_SHORT):
			O.create_text(M*F+F/2,A(17),text=b,anchor='center',font=B.f_hour,fill=D[_I])
			if M:O.create_line(M*F,A(6),M*F,A(34),fill=D[_N])
		O.create_line(0,A(34)-1,R,A(34)-1,fill=D[_N]);Y={}
		for H in B.blocks:
			if H.kind in(_A9,_Z):Y.setdefault(H.start.date(),[]).append(H)
		for(c,d)in enumerate(X):
			for(M,K)in enumerate(d):
				C,G=M*F,c*J;e=K.month==B.anchor.month
				if K==S:E.create_rectangle(C,G,C+F,G+J,fill=D[_AQ],outline='')
				if K==B.anchor:E.create_rectangle(C+1,G+1,C+F-1,G+J-1,outline=D[_J],width=2)
				E.create_line(C,G+J,C+F,G+J,fill=D[_N])
				if M:E.create_line(C,G,C,G+J,fill=D[_N])
				P=A(24);T=C+F/2
				if K==S:E.create_oval(T-P/2,G+A(5),T+P/2,G+A(5)+P,fill=D[_J],outline='')
				E.create_text(T,G+A(5)+P/2,text=str(K.day),font=B.f_bold,fill=(_c if DARK_MODE else _W)if K==S else D[_G]if e else D[_i]);N=sorted(Y.get(K,[]),key=lambda b:b.start);L=A(18);Z=int((J-A(34))//L);U=N if len(N)<=Z else N[:max(Z-1,0)];I=G+A(34)
				for H in U:
					a,g,f=B._block_colors(H);Q=B.sel_key==H.key
					if H.kind==_Z:E.create_rectangle(C+A(4),I,C+F-A(4),I+L-2,fill=D[_L],outline=D[_J]if Q else D[_N],width=2 if Q else 1);E.create_rectangle(C+A(4),I,C+A(7),I+L-2,fill=a,outline='');V=B._fit(f"{H.start:%H:%M} {H.name}",B.f_small,int(F-A(22)));E.create_text(C+A(12),I+(L-2)/2,text=V,anchor=_E,font=B.f_small,fill=D[_G])
					else:E.create_rectangle(C+A(4),I,C+F-A(4),I+L-2,fill=a,outline=D[_G]if Q else'',width=2 if Q else 1);V=B._fit(f"{H.start:%H:%M} {H.name}",B.f_small,int(F-A(16)));E.create_text(C+A(9),I+(L-2)/2,text=V,anchor=_E,font=B.f_small,fill=f)
					B.hits.append((C+A(4),I,C+F-A(4),I+L-2,H));I+=L
				if len(N)>len(U):E.create_text(C+A(10),I+A(2),anchor=_m,font=B.f_small,fill=D[_I],text=f"+{len(N)-len(U)} more")
				B.hits.append((C,G,C+F,G+J,K))
		B.body.yview_moveto(0);B._scrolled=_M
	def _draw_mini(B):
		D=_get_palette();A=B.S;E=B.mini;E.delete(_v);E.configure(bg=D[_B]);B.mini_hits=[];G=A(216)/7;H=B.mini_month;E.create_text(A(4),A(10),anchor=_E,text=f"{month_calendar.month_name[H.month]} {H.year}",font=B.f_bold,fill=D[_G])
		for(M,C,N)in(('‹',A(178),-1),('›',A(204),1)):E.create_text(C,A(10),text=M,font=B.f_head,fill=D[_I]);B.mini_hits.append((C-A(11),0,C+A(11),A(22),('nav',N)))
		for(J,O)in enumerate('MTWTFSS'):E.create_text(J*G+G/2,A(34),text=O,font=B.f_hour,fill=D[_i])
		P,R=B._range();K=date.today()
		for(Q,L)in enumerate(month_calendar.Calendar(0).monthdatescalendar(H.year,H.month)):
			F=A(52)+Q*A(24)
			if B.view.get()==_p and L[0]==week_start(P):E.create_rectangle(0,F-A(1),A(216),F+A(21),fill=D[_A0],outline='')
			for(J,I)in enumerate(L):
				C=J*G+G/2
				if I==K:E.create_oval(C-A(10),F,C+A(10),F+A(20),fill=D[_J],outline='')
				E.create_text(C,F+A(10),text=str(I.day),font=B.f_small,fill=(_c if DARK_MODE else _W)if I==K else D[_G]if I.month==H.month else D[_i]);B.mini_hits.append((C-G/2,F,C+G/2,F+A(24),(_e,I)))
	def _mini_click(A,event):
		C=event
		for(E,F,G,H,B)in A.mini_hits:
			if E<=C.x<=G and F<=C.y<=H:
				if B[0]=='nav':D=A.mini_month.month-1+B[1];A.mini_month=date(A.mini_month.year+D//12,D%12+1,1);A._draw_mini()
				else:A._set_anchor(B[1])
				return
	def _hit(B,event):
		D=event;E,F=B.body.canvasx(D.x),B.body.canvasy(D.y);C=_A
		for(G,H,I,J,A)in reversed(B.hits):
			if G<=E<=I and H<=F<=J:
				if isinstance(A,Block)and A.kind==_V:C=C or A;continue
				return A
		return C
	def _grid_point(A,event):
		D=event;B,F=A.S(60),A._canvas_width(A.body);E,G=A.body.canvasx(D.x),A.body.canvasy(D.y)
		if E<B:return
		H=min(6,int((E-B)/((F-B)/7)));C=A.hour_range[0]*60+(G-A.S(12))/A.S(52)*60;C=max(A.hour_range[0]*60,min(A.hour_range[1]*60,round(C/SNAP)*SNAP));return H,int(C)
	def _on_press(A,event):
		C=event;A.body.focus_set();A._press,A._dragged,A._press_ghost,A._fill_drag=_A,_M,_A,_A;E,F=A.body.canvasx(C.x),A.body.canvasy(C.y)
		if A.handle and A.handle[0]<=E<=A.handle[2]and A.handle[1]<=F<=A.handle[3]:A._fill_drag={_A_:A.handle[4],_AB:_A};return
		B=A._hit(C)
		if isinstance(B,Block)and B.kind==_AA and A.view.get()==_p:
			D=A._grid_point(C)
			if D:A._press,A._press_ghost=D,B;return
		if isinstance(B,Block):A._select_block(B);return
		if isinstance(B,date):A.anchor=B;A.mini_month=B.replace(day=1);A._close_panel();return
		if A.view.get()==_p:
			D=A._grid_point(C)
			if D:A._press=D
	def _on_drag(A,event):
		E=event
		if A._fill_drag:A._fill_motion(E);return
		if not A._press:return
		C=A._grid_point(E)
		if not C or C==A._press:return
		A._dragged=_K;F=week_start(A.anchor);G,H=sorted((F+timedelta(days=A._press[0]),F+timedelta(days=C[0])));D,B=sorted((A._press[1],C[1]));B=max(B,D+SNAP)
		if A._press_ghost is not _A and A._press_ghost.tt is not _A:D,B=A._snap_cells(A._press_ghost.tt,D,B)
		A.draft=G,H,D,B;A._repaint()
	def _on_release(A,event):
		if A._fill_drag:A._fill_finish()
		elif A._press and A._dragged and A.draft:
			B,C,D,E=A.draft
			if A._press_ghost is not _A and A._press_ghost.tt is not _A:A._open_fill(A._press_ghost.tt[_F],B,C,D,E)
			else:A._open_new_event(B,D,E,C)
		elif A._press and not A._dragged:
			if A._press_ghost is not _A:A._select_block(A._press_ghost)
			else:A._close_panel()
		A._press,A._dragged,A._press_ghost=_A,_M,_A
	def _layout_slots(A,tt):
		try:return[A for A in slot_layout(tt)if A[_AT]==_Z]
		except(KeyError,ValueError):return[]
	def _snap_cells(B,tt,a,z):A=[A for A in B._layout_slots(tt)if A[_g]<z and A[_h]>a];return(min(A[_g]for A in A),max(A[_h]for A in A))if A else(a,z)
	def _slot_at(C,tt,minute):
		A=minute;B=C._layout_slots(tt)
		if not B:return
		D=next((B for B in B if B[_g]<=A<B[_h]),_A);return D or min(B,key=lambda e:min(abs(A-e[_g]),abs(A-e[_h])))
	def _cells_in(C,tt,first,last,a,z):
		D=[A[_S]for A in C._layout_slots(tt)if A[_g]<z and A[_h]>a];B,A=[],first
		while A<=last:
			if DAYS[A.weekday()]in tt.get(_o,[]):B.append(DAYS[A.weekday()])
			A+=timedelta(days=1)
		return[(A,B)for A in B for B in D]
	def _fill_motion(A,event):
		D=A._fill_drag;B=D[_A_];C=A._grid_point(event);E=A._slot_at(B.tt,C[1])if C else _A
		if not C or E is _A:return
		F,G=sorted((B.start.weekday(),C[0]));H,I=sorted((B.period,E[_S]));D[_AB]=F,G,H,I;A._fill_preview=F,G,H,I,B.tt;A._repaint()
	def _fill_finish(B):
		C,B._fill_drag,B._fill_preview=B._fill_drag,_A,_A;A=C[_A_]
		if not C[_AB]or A.act is _A or A.tt is _A:B._repaint();return
		F,G,H,I=C[_AB];D=A.tt;J={A[_S]for A in B._layout_slots(D)};E=[(DAYS[B],C)for B in range(F,G+1)if DAYS[B]in D.get(_o,[])for C in range(H,I+1)if C in J and(B,C)!=(A.start.weekday(),A.period)]
		if not E:B._repaint();return
		B._apply_fill(D[_F],E,A.act[_H],A.act.get(_a,''),list(A.act.get(_k,[])))
	def _draw_free_time(A,c,dates,gutter,colw,y_of):
		E=dates;B=y_of;I=_get_palette();C=A.S;J=ScheduleResolver(A.state.document);O=J.build_actual_schedule(E[0],E[-1]);K=datetime.combine(E[0],datetime.min.time());P=J.calculate_free_time(O,K,K+timedelta(days=7))
		for(Q,R)in enumerate(E):
			F=datetime.combine(R,datetime.min.time())
			for L in P:
				S=max(L.start,F);T=min(L.end,F+timedelta(days=1));D=max((S-F).total_seconds()/60,A.hour_range[0]*60);G=min((T-F).total_seconds()/60,A.hour_range[1]*60)
				if G-D<15:continue
				H=gutter+Q*colw;c.create_rectangle(H+C(3),B(D),H+colw-C(3),B(G),fill=I[_AS],outline='')
				if B(G)-B(D)>=C(24):M,N=divmod(int(G-D),60);U='Free '+(f"{M}h "if M else'')+(f"{N}m"if N else'');c.create_text(H+C(10),B(D)+C(4),anchor=_m,text=U.strip(),font=A.f_small,fill=I[_I])
	def _on_double(A,event):
		B=A._hit(event)
		if isinstance(B,date):A.view.set(_p);A._set_anchor(B)
	def _grid_focus_in(A):
		if A.view.get()==_j:A.status_var.set('Month grid: arrow keys move between days, Enter opens that week.')
		else:A.status_var.set('Week grid: ↑ ↓ move between entries, ← → jump to the same time on the next day, Esc leaves.')
	def _nav_blocks(B):A={_Z:0,_A9:0,_AA:1};return sorted((B for B in B.blocks if B.kind in A),key=lambda b:(b.start,b.end,A[b.kind],b.name))
	def _selected_block(A):return next((B for B in A.blocks if B.key==A.sel_key),_A)if A.sel_key else _A
	def _grid_key(A,step):
		E,D=step
		if A.view.get()==_j:A._set_anchor(A.anchor+timedelta(days={(_A4,-1):-7,(_A4,1):7,('hop',-1):-1,('hop',1):1}[step]));return _V
		C=A._selected_block();B=A._nav_blocks()
		if C is _A:
			if E==_A4 and B:A._select_block(B[0]if D>0 else B[-1],focus=_M);return _V
			return
		if E==_A4:G=next((A for(A,B)in enumerate(B)if B.key==C.key),0);A._select_block(B[max(0,min(len(B)-1,G+D))],focus=_M);return _V
		H=C.start.date()+timedelta(days=D);F=[A for A in B if A.start.date()==H]
		if F:A._select_block(min(F,key=lambda b:abs(b.start_min-C.start_min)),focus=_M)
		return _V
	def _grid_activate(A):
		if A.view.get()==_j:A.view.set(_p);return _V
		B=A._selected_block()
		if B:A._select_block(B,focus=_K)
		return _V
	def _reset_context(A):A.edit_rule_id=_A;A.slot_ctx=_A;A.tt_id=_A;A.group_sel=_A;A.fill_ctx=_A;A.edit_source=_A;A._range_ctx=_A
	def _select_block(A,b,focus=_K):
		B=focus;A.sel_key=b.key;A.draft=_A
		if b.kind==_A9 and b.rule:A._open_event(b,B)
		elif b.kind in(_Z,_AA):A._open_slot(b,B)
		elif b.kind==_V:
			if b.tt:A._open_timetable(b.tt[_F],B,keep_selection=_K)
			else:A._close_panel()
		else:A.status_var.set('That entry can’t be matched to a rule, so it can’t be edited here.');A._show_panel(_A6)
		A._redraw()
		if not B:A._reveal(b)
	def _reveal(A,b):
		if A.view.get()==_j:return
		try:B=float(str(A.body.cget('scrollregion')).split()[3])
		except(IndexError,ValueError):return
		C=A.S(12)+(b.start_min-A.hour_range[0]*60)/60*A.S(52);D=A.S(12)+(b.end_min-A.hour_range[0]*60)/60*A.S(52);E=A.body.canvasy(0);F=A.body.canvasy(A.body.winfo_height())
		if B>0 and(C<E+A.S(8)or D>F-A.S(8)):A.body.yview_moveto(max(.0,(C-A.S(60))/B))
	def _new_event(A):B=A.anchor;C=datetime.now();D=(C.hour+1)*60 if B==date.today()and C.hour<22 else 540;A._open_new_event(B,D,D+60)
	def _known_activities(D):
		B={}
		for A in D.state.activities:
			if not is_generated_rule_id(A.id)and isinstance(A,(FixedActivity,FlexibleActivity)):B.setdefault(A.name,{_a:A.priority.value,_X:[]})
		for E in D.config[_P]:
			for C in E.get(_Y,[]):B.setdefault(C[_H],{_a:C.get(_a,''),_X:list(C.get(_k,[]))})
		return dict(sorted(B.items(),key=lambda kv:kv[0].casefold()))
	def _fill_reuse_lists(A):B=list(A._known_activities())or['–'];A.ev_reuse[_Ae]=B;A.fl_reuse[_Ae]=B;A.ev_reuse_var.set('');A.fl_reuse_var.set('')
	def _reuse_event(A):
		B=A._known_activities().get(A.ev_reuse_var.get())
		if B:
			A.ev_name.set(A.ev_reuse_var.get())
			if B[_a]:A.ev_priority.set(B[_a])
	def _reuse_fill(A):
		C=A.fl_reuse_var.get();B=A._known_activities().get(C)
		if not B:return
		A.fl_name.set(C);A.fl_priority.set(B[_a]);D=next((C for(C,A)in A._fill_group_choice.items()if A and A in B[_X]),_A8);A.fl_group_var.set(D)
	def _best_timetable_cells(B,first,last,a,z):
		A=_A,[]
		for C in B.config[_P]:
			D=B._cells_in(C,first,last,a,z)
			if len(D)>len(A[1]):A=C,D
		return A
	def _open_new_event(A,day,a,z,last=_A):
		C=last;B=day;C=C or B;A._reset_context();A.draft=B,C,a,z;A._range_ctx=B,C,a,z;A.sel_key=_A;I=C!=B;A.ev_title.set(_B6);A.ev_name.set('');A.ev_date.set(B.isoformat());A.ev_start.set(_clock(a));A.ev_end.set(_clock(z));A.ev_priority.set(_b);A.ev_until.set('');F,D=set(),B
		while D<=C:F.add(DAYS[D.weekday()]);D+=timedelta(days=1)
		for G in DAYS:A.ev_days[G].set(G in F)
		A.ev_repeat.set(_A7 if I else _d);A._sync_repeat_fields();A.ev_warn.set('');A.ev_error.set('');A.ev_delete.state([_Az]);A.ev_occ_frame.pack_forget();A._fill_reuse_lists();H,E=A._best_timetable_cells(B,C,a,z);A.ev_fill_btn.pack_forget()
		if H and E:A.ev_fill_btn.configure(text=f"Fill {len(E)} slot{_w if len(E)!=1 else""} of {H[_H]} instead");A.ev_fill_btn.pack(anchor=_E,pady=(0,8))
		A._update_hint();A._show_panel(_A1);A.ev_name_entry.focus_set();A._refresh_sidebar();A._redraw()
	def _open_event(A,b,focus=_K):
		C=b.rule;A._reset_context();A.edit_rule_id=C.id;A.edit_source=b.start.date();A.ev_title.set(_B8);A.ev_name.set(C.name);A.ev_date.set(b.start.date().isoformat());A.ev_start.set(_clock(b.start_min));A.ev_end.set(_clock(b.end_min));B=C.recurrence;D=B.type if B else RecurrenceType.ONCE;A.ev_priority.set(C.priority.value);F=set(B.weekdays)if B else{DAYS[b.start.weekday()]}
		for E in DAYS:A.ev_days[E].set(E in F)
		A.ev_until.set(B.end_date if B else'');A.ev_repeat.set(_d if D==RecurrenceType.ONCE else _AO if D==RecurrenceType.DAILY else _A7);A._sync_repeat_fields();A.ev_warn.set('');A.ev_error.set('');A.ev_delete.state([_Af]);A._fill_reuse_lists();A.ev_fill_btn.pack_forget();A._update_hint()
		if D!=RecurrenceType.ONCE:A.ev_hint.set(A.ev_hint.get()+' Edits above apply to the entire series.');A.ev_occ_title.set(f"Only {DAY_LONG[b.start.weekday()]}, {b.start.day} {month_calendar.month_abbr[b.start.month]}");A.ev_occ_date.set(b.start.date().isoformat());A.ev_occ_start.set(_clock(b.start_min));A.ev_occ_end.set(_clock(b.end_min));A.ev_occ_msg.set('');A.ev_occ_frame.pack(fill=_C)
		else:A.ev_occ_frame.pack_forget()
		A._show_panel(_A1)
		if focus:A.ev_name_entry.focus_set()
		A._refresh_sidebar()
	def _event_to_fill(A):
		if not A._range_ctx:return
		B,C,D,E=A._range_ctx;F,G=A._best_timetable_cells(B,C,D,E)
		if F and G:A._open_fill(F[_F],B,C,D,E)
	def _fill_to_event(A):
		if A.fill_ctx:B,C,D,E=A.fill_ctx[_AB];A._open_new_event(B,D,E,C)
	def _open_fill(A,tid,first,last,a,z):
		D=last;C=first;E=A._tt(tid);B=A._cells_in(E,C,D,a,z)if E else[]
		if not B:A._open_new_event(C,a,z,D);return
		A._reset_context();A.sel_key=_A;A.draft=C,D,a,z;A.fill_ctx={_x:tid,'cells':B,_AB:(C,D,a,z)};F=sorted({A for(A,B)in B},key=DAYS.index);G=sorted({A for(B,A)in B});I={(A.get(_e),int(A.get(_S,0)))for A in E.get(_Y,[])};H=sum(1 for A in B if A in I);J=f"{DAY_SHORT[DAYS.index(F[0])]}"+(f" to {DAY_SHORT[DAYS.index(F[-1])]}"if len(F)>1 else'');K=f"slot {G[0]}"+(f" to {G[-1]}"if len(G)>1 else'');L=f" {H} already {"has a subject and will be replaced"if H==1 else"have subjects and will be replaced"}."if H else'';A.fl_summary.set(f"{E[_H]}: {J}, {K} ({len(B)} slot{_w if len(B)!=1 else""}).{L}");A.fl_name.set('');A.fl_priority.set('');A.fl_error.set('');A._fill_group_choice={_A8:''};A._fill_group_choice.update({f"{A[_H]}  ({A[_F]})":A[_F]for A in A.config[_X]});A.fl_group[_Ae]=list(A._fill_group_choice);A.fl_group_var.set(_A8);A._fill_reuse_lists();A._show_panel('fill');A.fl_name_entry.focus_set();A._refresh_sidebar();A._redraw()
	def _save_fill(A):
		B=A.fill_ctx
		if not B:return
		C=A.fl_name.get().strip()
		if not C:A.fl_error.set('Give the slots a subject.');return
		D=A._fill_group_choice.get(A.fl_group_var.get(),'');E=A._apply_fill(B[_x],B['cells'],C,A.fl_priority.get(),[D]if D else[])
		if E:A.fl_error.set(E)
	def _apply_fill(A,tid,cells,name,priority,groups):
		K=priority;E=name
		def F(config,_state):
			F=A._tt(tid,config)
			if F is _A:raise ValueError(_Ag)
			N={A[_S]:A for A in A._layout_slots(F)};G=F.setdefault(_Y,[]);L=M=0
			for(D,C)in cells:
				H=N.get(C)
				if H is _A:continue
				B=next((A for A in G if A.get(_e)==D and int(A.get(_S,0))==C),_A)
				if B is _A:
					O={A[_F]for A in G};I,J=f"{D.lower()}_p{C}",2
					while I in O:I,J=f"{D.lower()}_p{C}_{J}",J+1
					B={_F:I,_e:D,_S:C};G.append(B);L+=1
				else:M+=1
				B.update({_H:E,_U:_clock(H[_g]),_f:_clock(H[_h]),_k:list(groups)})
				if K:B[_a]=K
				else:B.pop(_a,_A)
			return L,M
		try:C,B=A._commit(F,f"Filled slots with {E}")
		except Exception as D:A.status_var.set(f"Couldn’t fill the slots: {D}");return str(D)
		A._close_panel();G=f" ({B} replaced)"if B else'';A.status_var.set(f"Filled {C+B} slot{_w if C+B!=1 else""} with {E}{G}  ·  Saved {datetime.now():%H:%M}  ·  Ctrl+Z to undo");return''
	def _open_slot(A,b,focus=_K):
		C=b.tt
		if C is _A:A.status_var.set('This slot’s timetable could not be found in the timetable rules.');A._show_panel(_A6);return
		B=b.act or{};D=DAYS[b.start.weekday()];A._reset_context();A.slot_ctx={_x:C[_F],_e:D,_S:b.period,_AC:B.get(_F),'date':b.start.date()};A.sl_title.set(f"{C[_H]} · Slot {b.period}");A.sl_sub.set(f"{DAY_LONG[b.start.weekday()]}, repeats weekly");A.sl_name.set(B.get(_H,''));A.sl_start.set(_clock(b.start_min));A.sl_end.set(_clock(b.end_min));A.sl_priority.set(B.get(_a,''));A.sl_warn.set('');A.sl_error.set('');A.sl_clear.state([_Af]if B else[_Az]);A.sl_groups=list(B.get(_k,[]))
		for E in DAYS:A.sl_copy_days[E].set(_M)
		A._refresh_slot_groups();A._show_panel(_Z)
		if focus:A.sl_name_entry.focus_set()
		A._refresh_sidebar()
	def _refresh_slot_groups(A):
		B=_get_palette()
		for E in A.sl_groups_box.winfo_children():E.destroy()
		if not A.sl_groups:tk.Label(A.sl_groups_box,text='Not in any group.',font=A.f_small,bg=B[_B],fg=B[_I],anchor=_E).pack(fill=_C)
		for D in A.sl_groups:C=tk.Frame(A.sl_groups_box,bg=B[_B]);C.pack(fill=_C,pady=1);tk.Label(C,text=A._group_name(D),font=A.f_ui,bg=B[_B],fg=B[_G],anchor=_E).pack(side=_D,fill=_C,expand=_K);ttk.Button(C,text='Remove',style=_Q,command=lambda g=D:A._slot_remove_group(g)).pack(side=_T)
		F=[B for B in A.config[_X]if B[_F]not in A.sl_groups];A._group_choice={f"{A[_H]}  ({A[_F]})":A[_F]for A in F};A.sl_group_combo[_Ae]=list(A._group_choice);A.sl_group_var.set(next(iter(A._group_choice),''))
	def _slot_add_group(A):
		B=A._group_choice.get(A.sl_group_var.get())
		if not B:A.sl_error.set('No other group available. Create one under Groups on the left.');return
		A.sl_error.set('');A.sl_groups.append(B);A._slot_groups_changed(f"Added to {A._group_name(B)}")
	def _slot_remove_group(A,gid):
		B=gid
		if B in A.sl_groups:A.sl_groups.remove(B)
		A.sl_error.set('');A._slot_groups_changed(f"Removed from {A._group_name(B)}")
	def _slot_groups_changed(A,message):
		A._refresh_slot_groups()
		if A.slot_ctx and A.slot_ctx.get(_AC):A._save_slot()
		else:A.status_var.set(f"{message}. Saved together with the slot’s subject.")
	def _save_event(A):
		try:
			E=A.ev_name.get().strip()
			if not E:raise ValueError('Give the event a title.')
			C=parse_date(A.ev_date.get());H,I=parse_time(A.ev_start.get()),parse_time(A.ev_end.get())
			if H>=I:raise ValueError(_B9)
			N,O=_clock(H),_clock(I);B=A.ev_repeat.get();P=[B for B in DAYS if A.ev_days[B].get()]
			if B==_A7 and not P:raise ValueError('Pick at least one day for the weekly repeat.')
			F=parse_date(A.ev_until.get()).isoformat()if B!=_d and A.ev_until.get().strip()else _A
			if F and date.fromisoformat(F)<C:raise ValueError('“Repeat until” must be on or after the start date.')
			Q=Priority(A.ev_priority.get().lower());J=A.edit_rule_id;D=A.draft;K=[C]
			if B==_d and not J and D and D[0]!=D[1]:K=[D[0]+timedelta(days=A)for A in range((D[1]-D[0]).days+1)]
			def L(_config,state):
				G=state;A=next((A for A in G.activities if A.id==J),_A)if J else _A
				if A and is_generated_rule_id(A.id):raise ValueError('This belongs to a timetable. Edit it from its slot.')
				if A and not isinstance(A,FixedActivity):raise ValueError('This event is not a fixed activity.')
				if A and A.day_time_windows:raise ValueError(f"This rule has different times on different days. Change it from the command bar: change {A.id} --time HH:MM-HH:MM")
				D=A.recurrence if A else _A
				if B==_d:H=RecurrenceRule(type=RecurrenceType.ONCE)
				elif B==_AO:H=RecurrenceRule(type=RecurrenceType.DAILY,except_days=list(D.except_days)if D else[],start_date=(D.start_date if D else _A)or C.isoformat(),end_date=F)
				else:H=RecurrenceRule(type=RecurrenceType.WEEKLY,weekdays=P,except_days=list(D.except_days)if D else[],start_date=(D.start_date if D else _A)or C.isoformat(),end_date=F)
				if A:A.name,A.priority=E,Q;A.start_time,A.end_time=N,O;A.date=C.isoformat()if B==_d else _A;A.recurrence=H;G.replace_activity(A.id,A);return[A.id]
				I={_d:'custom__',_AO:'custom_daily__'}.get(B,'custom_weekly__');R,S=[],{A.id for A in G.activities};L=slug_id(E)
				for T in K:
					if B==_d:U=f"{I}{L}_{T.isoformat().replace("-","")}"if len(K)>1 else f"{I}{L}"
					else:U=f"{I}{L}"
					M=allocate_id(U,S);S.add(M);G.add_activity(FixedActivity(id=M,name=E,start_time=N,end_time=O,date=T.isoformat()if B==_d else _A,recurrence=H,priority=Q,scheduling_policy=SchedulingPolicy.FIXED));R.append(M)
				return R
			G=A._commit(L,f"Saved {E}",timetables=_M)
		except Exception as M:A.ev_error.set(str(M));return
		A.edit_rule_id=G[0];A.edit_source=C;A.draft=_A;A.ev_title.set(_B8);A.ev_error.set('');A.ev_delete.state([_Af]);A.ev_fill_btn.pack_forget();A._set_anchor(C);A.ev_warn.set(A._overlap_note(C,H,I,G[0]));R=f" on {len(G)} days"if len(G)>1 else'';A._saved(f"Saved “{E}”{R}")
	def _occurrence(A,mode):
		C=mode;E,B=A.edit_rule_id,A.edit_source
		if not E or B is _A:return
		try:
			if C==_Ac:F,D,G=OccurrenceAction.CANCEL,_A,_A
			else:
				D=parse_date(A.ev_occ_date.get());H,I=parse_time(A.ev_occ_start.get()),parse_time(A.ev_occ_end.get())
				if H>=I:raise ValueError(_B9)
				G=TimeInterval(_clock(H),_clock(I));F=OccurrenceAction.MOVE if D!=B else OccurrenceAction.CHANGE_TIME
			def K(_config,state):
				C=state;A=create_exception(C,E,F,B,D,G)
				if A.status=='REQUIRES_AI':H=', '.join(A.name for A in A.conflicts[:3])or'something else';raise ValueError(f"Clashes with {H}; nothing was changed.")
				C.document=A.state.document
			A._commit(K,f"{"Cancelled"if C==_Ac else"Changed"} {B.isoformat()}",timetables=_M)
		except Exception as L:A.ev_occ_msg.set(str(L));return
		A._close_panel();J=f"{DAY_SHORT[B.weekday()]} {B.day} {month_calendar.month_abbr[B.month]}";A._saved(f"Cancelled {J}"if C==_Ac else f"Updated {J}")
	def _delete_event(A):
		C=A.edit_rule_id;B=next((A for A in A.state.activities if A.id==C),_A)
		if not B or is_generated_rule_id(B.id):return
		def D(_config,state):state.remove_activity(C)
		try:A._commit(D,f"Deleted {B.name}",timetables=_M)
		except Exception as E:A.ev_error.set(str(E));return
		A._close_panel();A.status_var.set(f"Deleted “{B.name}”  ·  Ctrl+Z to undo")
	def _delete_selected(A):
		if A.edit_rule_id and A.panels[_A1].winfo_ismapped():A._delete_event()
	def _save_slot(A):
		B=A.slot_ctx
		if not B:return
		try:
			C=A.sl_name.get().strip()
			if not C:raise ValueError('Give the slot a subject, or click Clear.')
			E,H=parse_time(A.sl_start.get()),parse_time(A.sl_end.get())
			if E>=H:raise ValueError('The slot must end after it starts.')
			O,K=list(A.sl_groups),A.sl_priority.get();L,D,F,M=B[_x],B[_e],B[_S],B.get(_AC)
			def I(config,_state):
				N=A._tt(L,config)
				if N is _A:raise ValueError(_Ag)
				G=N.setdefault(_Y,[]);B=next((A for A in G if A[_F]==M),_A)if M else _A
				if B is _A:B=next((A for A in G if A[_e]==D and int(A.get(_S,0))==F),_A)
				if B is _A:
					P={A[_F]for A in G};I,J=f"{D.lower()}_p{F}",2
					while I in P:I,J=f"{D.lower()}_p{F}_{J}",J+1
					B={_F:I,_e:D,_S:F};G.append(B)
				B.update({_H:C,_U:_clock(E),_f:_clock(H),_k:O})
				if K:B[_a]=K
				else:B.pop(_a,_A)
				return B[_F]
			G=A._commit(I,f"Saved {C}")
		except Exception as J:A.sl_error.set(str(J));return
		N=datetime.combine(B['date'],datetime.min.time());A.sel_key=_Z,(N+timedelta(minutes=E)).isoformat(),C;B[_AC]=G;A.sl_error.set('');A.sl_clear.state([_Af]);A._refresh_slot_groups();A.sl_warn.set(A._overlap_note(B['date'],E,H,generated_rule_id(L,G)));A._redraw();A._saved(f"Saved {C} on {DAY_SHORT[DAYS.index(D)]}")
	def _copy_slot_to_days(A):
		B=A.slot_ctx
		if not B:return
		F=A._tt(B[_x]);C=A.sl_name.get().strip();D=[C for C in DAYS if A.sl_copy_days[C].get()and C!=B[_e]and C in(F or{}).get(_o,[])]
		if not C:A.sl_error.set('Give the slot a subject first.');return
		if not D:A.sl_error.set('Select at least one other active day to copy to.');return
		E=A._apply_fill(B[_x],[(A,B[_S])for A in D],C,A.sl_priority.get(),list(A.sl_groups))
		if E:A.sl_error.set(E)
	def _clear_slot(A):
		B=A.slot_ctx
		if not B or not B.get(_AC):return
		C,D=B[_x],B[_AC]
		def E(config,_state):
			B=A._tt(C,config)
			if B is _A:raise ValueError(_Ag)
			B[_Y]=[A for A in B.get(_Y,[])if A[_F]!=D]
		try:A._commit(E,'Cleared a slot')
		except Exception as F:A.sl_error.set(str(F));return
		A._close_panel();A.status_var.set('Cleared the subject  ·  Ctrl+Z to undo')
	def _open_timetable_from_slot(A):
		if A.slot_ctx:A._open_timetable(A.slot_ctx[_x])
	def _open_timetable(A,tid,focus=_K,keep_selection=_M):
		B=A._tt(tid)
		if not B:return
		A._reset_context()
		if not keep_selection:A.sel_key=_A
		A.draft=_A;A.tt_id=tid;A.tt_name.set(B.get(_H,''));A.tt_id_var.set(B[_F]);A.tt_desc.set(B.get(_t,''));A.tt_place.set(B.get(_A2,''))
		for D in DAYS:A.tt_days[D].set(D in B.get(_o,[]))
		A.tt_start.set(B[_U]);A.tt_end.set(B[_f]);A.tt_period.set(str(B.get(_AG,45)));A._load_break_rows(B.get(_AF,[]));A.tt_error.set('');C=[A for A in B.get(_Y,[])if A.get(_e)not in B.get(_o,[])];A.tt_warn.set(f"{len(C)} slot subject{_w if len(C)!=1 else""} fall on inactive days and are hidden."if C else'');A._show_panel(_AL);A._refresh_sidebar()
		if focus:A.tt_name_entry.focus_set()
		A._redraw()
	def _load_break_rows(A,breaks):
		for B in A._break_rows:B[_B0].destroy()
		A._break_rows=[]
		for C in breaks:A._add_break_row(C)
	def _add_break_row(A,brk=_A):B=brk;E=_get_palette();B=B or{};C=tk.Frame(A.tt_breaks_box,bg=E[_B],highlightthickness=1,highlightbackground=E[_N],padx=8,pady=6);C.pack(fill=_C,pady=(0,6));D={_B0:C,_Ah:{A:B for(A,B)in B.items()if A not in(_H,_U,_f)},_H:tk.StringVar(value=B.get(_H,'')),_g:tk.StringVar(value=B.get(_U,'')),_h:tk.StringVar(value=B.get(_f,''))};A._field(C,'Break name',D[_H],submit=A._save_timetable);F=A._pair(C);A._field(F,_AZ,D[_g],side=_A5,submit=A._save_timetable);A._field(F,_Aa,D[_h],side=_AN,submit=A._save_timetable);ttk.Button(C,text='Remove break',style=_Q,command=lambda r=D:A._remove_break_row(r)).pack(anchor=_E);A._break_rows.append(D)
	def _remove_break_row(A,row):row[_B0].destroy();A._break_rows=[A for A in A._break_rows if A is not row]
	def _read_breaks(H,day_start,day_end):
		J=day_end;I=day_start;K=[];C=[];L={A[_Ah][_F]for A in H._break_rows if A[_Ah].get(_F)}
		for M in H._break_rows:
			B,F,G=(M[A].get().strip()for A in(_H,_g,_h))
			if not(B or F or G):continue
			if not(B and F and G):raise ValueError('A break needs a name, start time, and end time.')
			D,E=parse_time(F),parse_time(G)
			if D>=E:raise ValueError(f"“{B}” must end after it starts.")
			if D<I or E>J:raise ValueError(f"“{B}” must fall inside the day ({_clock(I)}–{_clock(J)}).")
			A=dict(M[_Ah])
			if not A.get(_F):A[_F]=unique_id(_V,L);L.add(A[_F])
			A.update({_H:B,_U:_clock(D),_f:_clock(E)});A.setdefault(_a,_AE);A.setdefault(_B1,'never');K.append(A);C.append((D,E,B))
		C.sort()
		for((N,O,P),(Q,N,R))in zip(C,C[1:]):
			if Q<O:raise ValueError(f"“{P}” and “{R}” overlap.")
		return sorted(K,key=lambda b:_minutes(b[_U]))
	def _save_timetable(A):
		D=A.tt_id
		if not D:return
		try:
			B=A.tt_name.get().strip()
			if not B:raise ValueError('Give the timetable a name.')
			C=clean_id(A.tt_id_var.get(),_AL);E=[B for B in DAYS if A.tt_days[B].get()]
			if not E:raise ValueError('Pick at least one active day.')
			F,G=parse_time(A.tt_start.get()),parse_time(A.tt_end.get())
			if F>=G:raise ValueError('The day must end after it starts.')
			try:I=int(A.tt_period.get().strip())
			except ValueError:raise ValueError('Slot length must be a whole number of minutes.')from _A
			if not 1<=I<=1440:raise ValueError('Slot length must be between 1 and 1440 minutes.')
			J=A._read_breaks(F,G);L,M=A.tt_desc.get().strip(),A.tt_place.get().strip()
			def K(config,_state):
				K=config;H=A._tt(D,K)
				if H is _A:raise ValueError(_Ag)
				if C!=D and A._tt(C,K):raise ValueError('Another timetable already uses that ID.')
				H.update({_F:C,_H:B,_t:L,_A2:M,_o:E,_U:_clock(F),_f:_clock(G),_AG:I,_AF:J});return len([A for A in H.get(_Y,[])if A.get(_e)not in E])
			H=A._commit(K,f"Saved {B}")
		except Exception as N:A.tt_error.set(str(N));return
		A.tt_id=C;A.tt_error.set('');A.tt_warn.set(f"{H} slot subject{_w if H!=1 else""} fall on inactive days and are hidden."if H else'');A._load_break_rows(J);A._refresh_sidebar();A._redraw();A._saved(f"Saved {B}")
	def _delete_timetable(A):
		B=A._tt(A.tt_id)
		if not B:return
		C=len(B.get(_Y,[]))
		if not messagebox.askyesno('Delete timetable',f"Delete “{B[_H]}” and its {C} slot subject{_w if C!=1 else""}?\n\nCtrl+Z undoes this until you close the app.",parent=A.root):return
		D=B[_F]
		def E(config,_state):A=config;A[_P]=[A for A in A[_P]if A[_F]!=D]
		try:A._commit(E,f"Deleted {B[_H]}")
		except Exception as F:A.tt_error.set(str(F));return
		A._close_panel();A.status_var.set(f"Deleted “{B[_H]}”  ·  Ctrl+Z to undo")
	def _add_school_template(A):
		B='Added the School timetable'
		if A._tt(_AU):A._open_timetable(_AU);A.status_var.set('School week timetable already exists; opened it instead.');return
		C=_school_template()
		def D(config,_state):
			B=config
			for D in C[_X]:
				if not A._group(D[_F],B):B[_X].append(D)
			B[_P].extend(C[_P])
		try:A._commit(D,B)
		except Exception as E:A.status_var.set(f"Couldn’t add the template: {E}");return
		A._open_timetable(_AU);A._saved(B)
	def _add_blank_timetable(A):
		B=unique_id(_AL,{A[_F]for A in A.config[_P]});C=B.rsplit('_',1)[1]
		def D(config,_state):config[_P].append({_F:B,_H:f"Timetable {C}",_t:'',_A2:'',_o:['MON','TUE','WED','THU','FRI'],_U:'09:00',_f:'17:00',_AG:60,_AF:[],_Y:[]})
		try:A._commit(D,f"Added Timetable {C}")
		except Exception as E:A.status_var.set(f"Couldn’t add a timetable: {E}");return
		A._open_timetable(B);A._saved(f"Added Timetable {C}")
	def _members_of(D,gid):
		C=[]
		for B in D.config[_P]:
			for A in B.get(_Y,[]):
				if gid in A.get(_k,[]):C.append((B[_F],A[_F],f"{B[_H]}  ·  {DAY_SHORT[DAYS.index(A[_e])]} slot {A.get(_S,"?")}  ·  {A[_H]}"))
		return C
	def _open_group(A,gid,focus=_K):
		D=gid;B=A._group(D)
		if not B:return
		A._reset_context();A.sel_key=_A;A.draft=_A;A.group_sel=D;A.gp_name.set(B.get(_H,''));A.gp_id_var.set(B[_F]);A.gp_desc.set(B.get(_t,''));A.gp_error.set('');C=A._members_of(D);A._member_refs=[(A,B)for(A,B,C)in C];A.gp_members.delete(0,tk.END)
		for(E,E,F)in C:A.gp_members.insert(tk.END,F)
		if not C:A.gp_members.insert(tk.END,'No slots yet. Add this group from a slot’s panel.')
		A.gp_members_lbl.configure(text=f"Members ({len(C)})");A._show_panel(_AM);A._refresh_sidebar()
		if focus:A.gp_name_entry.focus_set()
		A._redraw()
	def _jump_to_member(A):
		B=A.gp_members.curselection()
		if not B or B[0]>=len(A._member_refs):return
		C,D=A._member_refs[B[0]];H=A._tt(C);E=next((A for A in(H or{}).get(_Y,[])if A[_F]==D),_A)
		if not E:return
		F=week_start(A.anchor)+timedelta(days=DAYS.index(E[_e]));A.view.set(_p);A._set_anchor(F);G=next((A for A in A.blocks if A.kind==_Z and A.tt and A.tt[_F]==C and A.act and A.act[_F]==D and A.start.date()==F),_A)
		if G:A._select_block(G,focus=_M)
		else:A.status_var.set('That slot isn’t on the grid this week.')
	def _add_group(A):
		B=unique_id(_AM,{A[_F]for A in A.config[_X]});C=B.rsplit('_',1)[1]
		def D(config,_state):config[_X].append({_F:B,_H:f"New group {C}",_t:''})
		try:A._commit(D,f"Added group {C}")
		except Exception as E:A.status_var.set(f"Couldn’t add a group: {E}");return
		A._open_group(B);A._saved(f"Added New group {C}")
	def _save_group(A):
		C=A.group_sel
		if not C:return
		try:
			D=A.gp_name.get().strip()
			if not D:raise ValueError('Give the group a name.')
			B=clean_id(A.gp_id_var.get(),_AM);H=A.gp_desc.get().strip()
			def E(config,_state):
				E=config;F=A._group(C,E)
				if F is _A:raise ValueError('That group no longer exists.')
				if B!=C and A._group(B,E):raise ValueError('Another group already uses that ID.')
				F.update({_F:B,_H:D,_t:H})
				if B!=C:
					for I in E[_P]:
						for G in I.get(_Y,[]):G[_k]=[B if A==C else A for A in G.get(_k,[])]
			A._commit(E,f"Saved {D}")
		except Exception as F:A.gp_error.set(str(F));return
		A.group_sel=B;A.gp_error.set('');A._open_group(B,focus=_M);A._saved(f"Saved {D}")
	def _delete_group(A):
		B=A._group(A.group_sel)
		if not B:return
		C=B[_F]
		def D(config,_state):
			A=config;A[_X]=[A for A in A[_X]if A[_F]!=C]
			for D in A[_P]:
				for B in D.get(_Y,[]):B[_k]=[A for A in B.get(_k,[])if A!=C]
		try:A._commit(D,f"Deleted group {B[_H]}")
		except Exception as E:A.gp_error.set(str(E));return
		A._close_panel();A.status_var.set(f"Deleted group “{B[_H]}”  ·  Ctrl+Z to undo")
	def _row(A,parent,title,subtitle,edge,active,command):
		I=active;H=subtitle;F=command;C=_get_palette();D=C[_A0]if I else C[_B];B=tk.Frame(parent,bg=D,padx=8,pady=5,cursor=_Ap,takefocus=_K,highlightthickness=1,highlightbackground=C[_J]if I else C[_B],highlightcolor=C[_J]);B.pack(fill=_C,pady=1);G=tk.Canvas(B,width=A.S(12),height=A.S(12),bg=D,highlightthickness=0);G.pack(side=_D,padx=(0,8),anchor='n',pady=3);G.create_oval(1,1,A.S(11),A.S(11),fill=edge,outline='');E=tk.Frame(B,bg=D);E.pack(side=_D,fill=_C,expand=_K);tk.Label(E,text=title,font=A.f_bold,bg=D,fg=C[_G],anchor=_E,justify=_D,wraplength=A.S(172)).pack(fill=_C)
		if H:tk.Label(E,text=H,font=A.f_small,bg=D,fg=C[_I],anchor=_E,justify=_D,wraplength=A.S(172)).pack(fill=_C)
		for J in(B,G,E,*B.winfo_children(),*E.winfo_children()):J.bind(_AV,lambda _e:F())
		B.bind(_y,lambda _e:F());B.bind(_Aq,lambda _e:F());return B
	def _refresh_sidebar(A):
		C=_get_palette()
		for H in(A.tt_rows,A.group_rows):
			for I in H.winfo_children():I.destroy()
		if not A.config[_P]:tk.Label(A.tt_rows,text='No timetables yet. Click + to add one.',wraplength=A.S(210),justify=_D,anchor=_E,font=A.f_small,bg=C[_B],fg=C[_I]).pack(fill=_C,pady=4)
		for B in A.config[_P]:
			D=[A for A in DAYS if A in B.get(_o,[])];J=f"{DAY_SHORT[DAYS.index(D[0])]}–{DAY_SHORT[DAYS.index(D[-1])]}"if len(D)>1 else DAY_SHORT[DAYS.index(D[0])]if D else'No days';F=f"{J} · {B.get(_U,"")}–{B.get(_f,"")}"
			if B.get(_A2):F+=f"\n{B[_A2]}"
			A._row(A.tt_rows,B[_H],F,C[_J],B[_F]==A.tt_id,lambda tid=B[_F]:A._open_timetable(tid))
		if not A.config[_X]:tk.Label(A.group_rows,text='No groups yet. Click + to label related slots.',wraplength=A.S(210),justify=_D,anchor=_E,font=A.f_small,bg=C[_B],fg=C[_I]).pack(fill=_C,pady=4)
		for E in A.config[_X]:G=len(A._members_of(E[_F]));A._row(A.group_rows,E[_H],f"{G} slot{_w if G!=1 else""}",C[_s]['LOW'][0],E[_F]==A.group_sel,lambda gid=E[_F]:A._open_group(gid))
	def _tick(A):
		if A.view.get()==_p:A._redraw()
		A.root.after(60000,A._tick)
def main(focus=_A):
	try:import ctypes as B;B.windll.shcore.SetProcessDpiAwareness(1)
	except Exception:0
	A=tk.Tk();UnifiedCalendarGUI(A,focus=focus);A.mainloop()
if __name__=='__main__':main()