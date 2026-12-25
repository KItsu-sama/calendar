'Rich-based terminal output for the calendar CLI.\n\nCentralizes styled terminal output so the CLI, the interactive helper, and\nother modules can print colored messages, tables, and structured data through\na single helper instead of scattering ``print()`` calls across the codebase.\n'
from __future__ import annotations
_B='bold magenta'
_A=None
import json
from typing import Optional
from rich.console import Console
from rich.table import Table
from rich.theme import Theme
_THEME=Theme({'success':'green','error':'bold red','warning':'yellow','info':'cyan','highlight':_B,'muted':'dim'})
class Terminal:
	'Handle styled terminal output using Rich.\n\n    Parameters\n    ----------\n    console:\n        Optional Rich ``Console`` to write through. When omitted a default\n        console with the application theme is created. Injecting a console\n        makes it straightforward to capture or stub output in tests.\n    '
	def __init__(A,console=_A):A.console=console or Console(theme=_THEME)
	def success(A,message):'Print a success message in green.';A.console.print(f"[success]✓[/success] {message}")
	def error(A,message):'Print an error message in bold red.';A.console.print(f"[error]✗[/error] {message}")
	def warning(A,message):'Print a warning message in yellow.';A.console.print(f"[warning]![/warning] {message}")
	def info(A,message):'Print an informational message in cyan.';A.console.print(f"[info]->[/info] {message}")
	def print(A,message,style=_A):'Print a message with an optional Rich style.';A.console.print(message,style=style)
	def rule(A,title=_A,style='muted'):'Print a horizontal rule, optionally with a centered title.';A.console.rule(title,style=style)
	def table(D,rows,columns=_A,title=_A):
		'Print a colorized table from a list of dictionaries.';B=rows;A=columns
		if not B:D.info('No results');return
		A=A or list(B[0].keys());C=Table(title=title,header_style=_B)
		for E in A:C.add_column(E,style='dim',no_wrap=True)
		for F in B:C.add_row(*[str(F.get(A,''))for A in A])
		D.console.print(C)
	def json(A,value,title=_A):
		'Print a JSON-serializable value with syntax highlighting.';B=title
		if B:A.rule(B)
		A.console.print_json(json.dumps(value,indent=2,default=str))
terminal=Terminal()