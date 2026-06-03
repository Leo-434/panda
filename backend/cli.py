"""Terminal entry point.

Usage:
    uv run learn-agent
    uv run learn-agent --resume <thread-id>
    uv run python -m backend.cli

The CLI is a thin loop:

    1. read a line of user input (prompt-toolkit, multi-line capable)
    2. stream the agent's response (via runtime.streaming.iter_events)
    3. render each event (rich)
    4. repeat

It does not contain any agent logic — that lives in ``backend.agent`` and
``backend.middleware``. Adding new tools / phases never requires touching
this file.
"""

from __future__ import annotations

import sys
from typing import Annotated

import typer
from langchain_core.messages import HumanMessage
from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from backend.config import has_api_key, model_identifier, settings
from backend.runtime.session import Session, open_session
from backend.runtime.streaming import StreamEvent, iter_events

app = typer.Typer(
    add_completion=False,
    help="learn-agent — a LangChain-based coding agent.",
)
console = Console()


# --- Rendering ---------------------------------------------------------------


def _render_event(event: StreamEvent, state: dict) -> None:
    """Pretty-print one stream event.

    ``state`` is a tiny mutable holder kept across events of one turn:

        {"streaming_text": bool}

    Token-level streaming means a single AI message arrives as many
    ``text`` events. We print each delta with ``end=""`` so they
    concatenate into one line, then flush a newline before any
    non-text event (tool call, tool result, error) or at the end of
    the turn so the next panel doesn't overprint the streamed text.
    """
    streaming = state.get("streaming_text", False)

    def _flush_streaming() -> None:
        if state.get("streaming_text"):
            console.print()  # close the current AI line cleanly
            state["streaming_text"] = False

    if event.kind == "text":
        text = event.payload.get("text", "")
        if not text:
            return
        # First text delta of this AI bubble — no leading newline yet.
        # Print the delta inline; mark that we're mid-stream so a
        # later non-text event knows to flush.
        console.print(Text(text, style="white"), end="")
        state["streaming_text"] = True
    elif event.kind == "tool_call":
        _flush_streaming()
        name = event.payload.get("name", "tool")
        args = event.payload.get("args", {})
        console.print(
            Panel.fit(
                _format_args(args),
                title=f"[cyan]→ {name}[/cyan]",
                border_style="cyan",
            )
        )
    elif event.kind == "tool_result":
        _flush_streaming()
        name = event.payload.get("name", "tool")
        content = event.payload.get("content", "")
        truncated = content if len(content) <= 1000 else content[:1000] + "\n... (truncated)"
        console.print(
            Panel(
                truncated or "(empty)",
                title=f"[green]✓ {name}[/green]",
                border_style="green",
            )
        )
    elif event.kind == "permission_required":
        _flush_streaming()
        tool_name = event.payload.get("tool_name", "tool")
        reason = event.payload.get("reason", "approval needed")
        detail = event.payload.get("detail", "")
        console.print(
            Panel(
                f"[bold yellow]{reason}[/bold yellow]\n\n{detail}",
                title=f"[yellow]⚠ {tool_name} paused for approval[/yellow]",
                border_style="yellow",
            )
        )
    elif event.kind == "error":
        _flush_streaming()
        console.print(
            f"[red]Error:[/red] {event.payload.get('message', 'unknown error')}"
        )


def _format_args(args: dict | str | None) -> str:
    if not args:
        return "(no args)"
    if isinstance(args, str):
        return args
    lines = []
    for k, v in args.items():
        rendered = repr(v)
        if len(rendered) > 200:
            rendered = rendered[:200] + "..."
        lines.append(f"[bold]{k}[/bold] = {rendered}")
    return "\n".join(lines)


# --- Loop --------------------------------------------------------------------


def _stream_turn(session: Session, user_text: str) -> None:
    """Send one user message and render the agent's full response stream.

    Uses ``stream_mode=["messages", "updates"]`` so AI text streams
    token-by-token while tool calls / results arrive as discrete
    chunks. ``_render_event`` keeps a small ``state`` dict so it can
    flush a trailing newline when a tool panel breaks the streamed
    text mid-way.
    """
    inputs = {"messages": [HumanMessage(content=user_text)]}
    state: dict = {"streaming_text": False}
    try:
        stream = session.agent.stream(
            inputs,
            config=session.config,
            stream_mode=["messages", "updates"],
        )
        for event in iter_events(stream):
            _render_event(event, state)
    except KeyboardInterrupt:
        if state.get("streaming_text"):
            console.print()
        console.print("[yellow](interrupted)[/yellow]")
    except Exception as e:  # noqa: BLE001
        if state.get("streaming_text"):
            console.print()
        console.print(f"[red]Agent error:[/red] {type(e).__name__}: {e}")
    else:
        # Flush any trailing AI text that didn't get followed by a
        # tool panel — without this, the prompt prints on the same
        # line as the last token.
        if state.get("streaming_text"):
            console.print()


def _read_user_line(pt_session: PromptSession | None) -> str | None:
    """Read one user line; return None on EOF/quit.

    Falls back to ``input()`` when prompt_toolkit cannot initialize (e.g.
    inside Git Bash without winpty). This is only a presentation fallback —
    history navigation is lost, but the loop still works.
    """
    try:
        if pt_session is not None:
            text = pt_session.prompt(FormattedText([("ansicyan bold", "you > ")]))
        else:
            text = input("you > ")
    except (EOFError, KeyboardInterrupt):
        return None
    text = text.strip()
    if text.lower() in {"q", "quit", "exit", ":q"}:
        return None
    if not text:
        return ""  # empty line, ignore
    return text


def _make_prompt_session() -> PromptSession | None:
    """Try to make a prompt_toolkit session; return None on failure."""
    try:
        return PromptSession(history=InMemoryHistory())
    except Exception:  # noqa: BLE001 — terminal init failures vary by OS
        return None


def _confirm_in_terminal(reason: str, detail: str) -> bool:
    """Permission HITL prompt rendered in the same terminal as the CLI.

    Used by ``PermissionMiddleware`` whenever a tool call looks
    destructive but isn't on the hard deny list.
    """
    console.print()
    console.print(
        Panel(
            f"[bold yellow]{reason}[/bold yellow]\n\n{detail}",
            title="[yellow]⚠ permission required[/yellow]",
            border_style="yellow",
        )
    )
    try:
        answer = input("Allow this tool call? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"y", "yes"}


def _print_banner(session: Session) -> None:
    console.rule("[bold cyan]learn-agent[/bold cyan]")
    console.print(
        f"[dim]model:[/dim] {model_identifier()}    "
        f"[dim]thread:[/dim] {session.thread_id[:8]}…    "
        f"[dim]db:[/dim] {session.db_path.name}"
    )
    console.print("[dim]Type your request, Enter to send. q to quit.[/dim]")
    console.rule()


# --- Commands ----------------------------------------------------------------


@app.command()
def chat(
    resume: Annotated[
        str | None,
        typer.Option("--resume", help="Resume a previous thread by id."),
    ] = None,
) -> None:
    """Start an interactive chat session (default command)."""
    if not has_api_key():
        console.print(
            "[red]No API key configured for the selected model provider.[/red] "
            "Copy .env.example to .env and set the relevant key "
            "(OPENAI_API_KEY / DEEPSEEK_API_KEY / ANTHROPIC_API_KEY / ...)."
        )
        raise typer.Exit(code=2)

    session = open_session(thread_id=resume, confirmer=_confirm_in_terminal)
    pt_session = _make_prompt_session()

    _print_banner(session)

    while True:
        user_text = _read_user_line(pt_session)
        if user_text is None:
            console.print("[dim]bye[/dim]")
            return
        if not user_text:
            continue
        _stream_turn(session, user_text)
        console.print()


@app.callback(invoke_without_command=True)
def _default(ctx: typer.Context) -> None:
    """Run ``chat`` when no subcommand is given."""
    if ctx.invoked_subcommand is None:
        chat()


if __name__ == "__main__":  # pragma: no cover
    try:
        app()
    except KeyboardInterrupt:
        sys.exit(130)
