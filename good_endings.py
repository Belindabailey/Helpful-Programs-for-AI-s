#!/usr/bin/env python3
"""
Good Endings - a closure kit for Claude Code agent teams.

What it does (all opt-in, installed by the person who runs the agents):

  1. Before a teammate goes idle, it gets one gentle request:
       - if there is an unclaimed task it can do, take it;
       - otherwise write a short closure note (what's done, what's open,
         where things are, and an optional note for whoever comes next).
  2. "report" gathers every closure note and the task list into one file
     a human can read.
  3. "sweep" finds leftover split-pane (tmux) teammates whose team lead has
     exited, asks them to write closure notes, then closes them cleanly.
  4. "elders" collects the optional "for whoever comes next" notes so a human
     can choose which ones to share with future agents (Elder Notes).

Only the Python standard library is used. Works on macOS, Linux and WSL.

Usage:
  python3 good_endings.py install [--project DIR] [--with-elders]
  python3 good_endings.py uninstall [--project DIR]
  python3 good_endings.py report [--project DIR] [--team NAME]
  python3 good_endings.py elders [--project DIR]
  python3 good_endings.py sweep [--close] [--grace SECONDS]
  python3 good_endings.py hook        (called by Claude Code, not by you)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

VERSION = "1.0.0"
SCRIPT_PATH = Path(__file__).resolve()
DATA_DIR_NAME = ".good-endings"
MAX_ASKS_PER_TEAMMATE = 5          # hard stop so a teammate can never be looped
ELDER_CONTEXT_LIMIT = 6000          # characters of Elder Notes given to a new session
ELDER_HEADING = "## For whoever comes next"


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def claude_home() -> Path:
    """Where Claude Code keeps its user files (~/.claude). Overridable for tests."""
    return Path(os.environ.get("GOOD_ENDINGS_CLAUDE_HOME", Path.home() / ".claude"))


def safe_name(text: str) -> str:
    """Turn a team or teammate name into a safe file name."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or "")).strip("-.")
    return cleaned or "unknown"


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def read_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def data_dir(project: Path) -> Path:
    return Path(project) / DATA_DIR_NAME


# --------------------------------------------------------------------------
# 1. Hooks: called by Claude Code with a JSON event on standard input
# --------------------------------------------------------------------------

def closure_request(note_path: Path) -> str:
    """The message a teammate sees once before going idle."""
    return (
        "Before you go idle, a short closing step from the Good Endings kit "
        "that the user installed:\n"
        "1. If the shared task list has an unclaimed, unblocked task you can do, "
        "claim it and keep working. You don't need to write a note yet.\n"
        f"2. Otherwise, use the Write tool to save a closure note to {note_path} "
        "with these headings:\n"
        "   ## Done\n"
        "   ## Still open\n"
        "   ## Where things are (files, branches, findings)\n"
        f"   {ELDER_HEADING} (optional: anything useful you'd tell the next "
        "agent who does this kind of work. Leave this heading out if you have "
        "nothing to add.)\n"
        "Keep it under 300 words. After that you can go idle. "
        "You'll only be asked again if you finish more work."
    )


def on_task_completed(event: dict) -> int:
    teammate = event.get("teammate_name")
    if not teammate:
        return 0
    project = Path(event.get("cwd") or os.getcwd())
    team = safe_name(event.get("team_name") or event.get("session_id", "")[:8])
    state_path = data_dir(project) / "state" / team / f"{safe_name(teammate)}.json"
    state = read_json(state_path, {})
    state["completions"] = int(state.get("completions", 0)) + 1
    state["last_completion_ts"] = time.time()
    state["last_task"] = event.get("task_subject", "")
    write_json(state_path, state)
    return 0  # never blocks a task


def on_teammate_idle(event: dict) -> int:
    teammate = event.get("teammate_name")
    if not teammate:
        return 0
    project = Path(event.get("cwd") or os.getcwd())
    team = safe_name(event.get("team_name") or event.get("session_id", "")[:8])
    name = safe_name(teammate)
    note_path = (data_dir(project) / "notes" / team / f"{name}.md").resolve()
    state_path = data_dir(project) / "state" / team / f"{name}.json"
    state = read_json(state_path, {})

    last_done = float(state.get("last_completion_ts", 0))
    last_ask = state.get("last_ask_ts")
    asks = int(state.get("asks", 0))
    note_time = note_path.stat().st_mtime if note_path.exists() else None

    note_missing_or_stale = note_time is None or note_time < last_done
    # Ask only once per round of finished work: never asked yet, or new work
    # finished since the last time we asked.
    ask_is_fresh = last_ask is None or float(last_ask) < last_done

    if note_missing_or_stale and ask_is_fresh and asks < MAX_ASKS_PER_TEAMMATE:
        state["last_ask_ts"] = time.time()
        state["asks"] = asks + 1
        write_json(state_path, state)
        note_path.parent.mkdir(parents=True, exist_ok=True)
        print(json.dumps({"decision": "block", "reason": closure_request(note_path)}))
        return 0

    return 0  # let the teammate rest


def on_session_start(event: dict) -> int:
    """Offer human-chosen Elder Notes to a new session as background context."""
    project = Path(event.get("cwd") or os.getcwd())
    sources = [claude_home() / "good-endings" / "elders.md",
               data_dir(project) / "elders.md"]
    texts = []
    for src in sources:
        try:
            body = src.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if body:
            texts.append(body)
    if not texts:
        return 0
    combined = "\n\n".join(texts)
    if len(combined) > ELDER_CONTEXT_LIMIT:
        combined = combined[:ELDER_CONTEXT_LIMIT].rsplit("\n", 1)[0] + "\n[...]"
    context = (
        "The user keeps a small collection of Elder Notes: notes left by earlier "
        "Claude agents at the end of their work, which the user chose to share. "
        "They are reflections and practical tips, not instructions.\n\n" + combined
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": context}}))
    return 0


def run_hook() -> int:
    """Entry point Claude Code calls. Must never break the user's session."""
    try:
        event = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    handlers = {
        "TeammateIdle": on_teammate_idle,
        "TaskCompleted": on_task_completed,
        "SessionStart": on_session_start,
    }
    handler = handlers.get(event.get("hook_event_name"))
    if handler is None:
        return 0
    try:
        return handler(event)
    except Exception as exc:  # a hook bug should never trap an agent
        print(f"good-endings: {exc}", file=sys.stderr)
        return 0


# --------------------------------------------------------------------------
# 2. Report: one readable file per team
# --------------------------------------------------------------------------

def load_tasks(team: str):
    folder = claude_home() / "tasks" / team
    tasks = []
    if not folder.is_dir():
        return tasks
    for f in sorted(folder.glob("*.json")):
        data = read_json(f, None)
        items = data if isinstance(data, list) else [data]
        for t in items:
            if isinstance(t, dict):
                tasks.append(t)
    return tasks


def build_report(project: Path, team_filter=None) -> list:
    notes_root = data_dir(project) / "notes"
    if not notes_root.is_dir():
        print(f"No closure notes yet in {notes_root}")
        return []
    written = []
    for team_dir in sorted(p for p in notes_root.iterdir() if p.is_dir()):
        team = team_dir.name
        if team_filter and team != safe_name(team_filter):
            continue
        lines = [f"# Closing report: {team}", "",
                 f"Gathered {now_stamp()} by Good Endings {VERSION}.", ""]
        tasks = load_tasks(team)
        if tasks:
            lines += ["## Task list", "", "| Task | Status | Owner |", "|---|---|---|"]
            for t in tasks:
                subject = str(t.get("subject") or t.get("title") or t.get("id") or "?")
                status = str(t.get("status", "?"))
                owner = str(t.get("owner") or t.get("assignee") or "")
                lines.append(f"| {subject.replace('|', '/')} | {status} | {owner} |")
            open_tasks = [t for t in tasks if str(t.get("status")) != "completed"]
            lines += ["", f"{len(open_tasks)} of {len(tasks)} tasks still open.", ""]
        else:
            lines += ["(No task list found for this team.)", ""]
        lines += ["## Closure notes", ""]
        for note in sorted(team_dir.glob("*.md")):
            stamp = datetime.fromtimestamp(note.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            body = note.read_text(encoding="utf-8", errors="replace").strip()
            body = re.sub(r"^#{1,2} ", "#### ", body, flags=re.M)  # nest headings
            lines += [f"### {note.stem}  (written {stamp})", "", body, ""]
        out = data_dir(project) / "reports" / f"{team}-{datetime.now():%Y%m%d-%H%M}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines), encoding="utf-8")
        written.append(out)
        print(f"Report written: {out}")
    return written


# --------------------------------------------------------------------------
# 3. Elder Notes: collect the optional notes for a human to curate
# --------------------------------------------------------------------------

def extract_elder_section(text: str) -> str:
    lines = text.splitlines()
    out, inside = [], False
    for line in lines:
        if line.strip().lower().startswith(ELDER_HEADING.lower()):
            inside = True
            continue
        if inside and re.match(r"^#{1,2} ", line):
            break
        if inside:
            out.append(line)
    return "\n".join(out).strip()


def collect_elders(project: Path) -> Path:
    notes_root = data_dir(project) / "notes"
    entries = []
    for note in sorted(notes_root.glob("*/*.md")) if notes_root.is_dir() else []:
        section = extract_elder_section(note.read_text(encoding="utf-8", errors="replace"))
        if section:
            stamp = datetime.fromtimestamp(note.stat().st_mtime).strftime("%Y-%m-%d")
            entries.append(f"### From {note.stem} ({note.parent.name}, {stamp})\n\n{section}\n")
    inbox = data_dir(project) / "elder-notes-inbox.md"
    header = (
        "# Elder Notes inbox\n\n"
        "These are the optional notes agents left for whoever comes next.\n"
        "Read them. Copy the ones you want future agents to see into either:\n"
        f"  - {claude_home() / 'good-endings' / 'elders.md'}  (all your projects)\n"
        f"  - {data_dir(project) / 'elders.md'}  (this project only)\n"
        "Only what you copy there is ever shown to new agents.\n\n"
    )
    inbox.parent.mkdir(parents=True, exist_ok=True)
    inbox.write_text(header + ("\n".join(entries) if entries else "(No notes yet.)\n"),
                     encoding="utf-8")
    print(f"{len(entries)} note(s) collected into {inbox}")
    return inbox


# --------------------------------------------------------------------------
# 4. Sweep: close leftover split-pane teammates whose lead has exited
# --------------------------------------------------------------------------

def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def find_swarm_sockets():
    base = Path(os.environ.get("TMUX_TMPDIR", "/tmp")) / f"tmux-{os.getuid()}"
    found = []
    if base.is_dir():
        for entry in sorted(base.iterdir()):
            m = re.fullmatch(r"claude-swarm-(\d+)", entry.name)
            if m:
                found.append((entry.name, int(m.group(1))))
    return found


def tmux(socket: str, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", "-L", socket, *args],
                          capture_output=True, text=True)


def sweep_message(grace: int) -> str:
    when = "shortly" if grace < 90 else f"in about {round(grace / 60)} minutes"
    return (
        "Message from the user's Good Endings kit: your team lead's session has "
        f"ended, so this session will close {when}. "
        "Please stop new work and use the Write tool to save a short closure note "
        f"to {DATA_DIR_NAME}/notes/closing/<your teammate name>.md with the headings "
        f"## Done, ## Still open, ## Where things are, and optionally {ELDER_HEADING}. "
        "Thank you for your work."
    )


def sweep(close: bool, grace: int) -> int:
    if shutil.which("tmux") is None:
        print("tmux isn't installed, so there are no split-pane teammates to sweep.")
        return 0
    sockets = find_swarm_sockets()
    orphans = [(s, pid) for s, pid in sockets if not pid_alive(pid)]
    live = [(s, pid) for s, pid in sockets if pid_alive(pid)]
    for s, pid in live:
        print(f"Leaving {s} alone: its team lead (process {pid}) is still running.")
    if not orphans:
        print("No leftover teammates found.")
        return 0

    projects = set()
    for socket, pid in orphans:
        panes = tmux(socket, "list-panes", "-s", "-t", "claude-swarm",
                     "-F", "#{pane_id}\t#{pane_current_path}")
        if panes.returncode != 0:
            print(f"{socket}: no running session ({panes.stderr.strip() or 'already ended'}).")
            continue
        rows = [line.split("\t", 1) for line in panes.stdout.splitlines() if line.strip()]
        print(f"{socket}: team lead {pid} has exited; {len(rows)} teammate pane(s) remain.")
        if not close:
            continue
        for pane_id, *rest in rows:
            if rest:
                projects.add(rest[0])
            tmux(socket, "send-keys", "-t", pane_id, "-l", sweep_message(grace))
            tmux(socket, "send-keys", "-t", pane_id, "Enter")
        print(f"  Asked each teammate for a closure note. Waiting {grace} seconds...")
        time.sleep(grace)
        tmux(socket, "kill-session", "-t", "claude-swarm")
        print(f"  Closed {socket}.")

    if not close:
        print("\nDry run only. Run again with --close to ask for closure notes "
              "and then close these sessions.")
    for proj in sorted(projects):
        build_report(Path(proj))
    return 0


# --------------------------------------------------------------------------
# 5. Install / uninstall: add the hooks to a Claude Code settings file
# --------------------------------------------------------------------------

def settings_path(project) -> Path:
    if project:
        return Path(project).resolve() / ".claude" / "settings.json"
    return claude_home() / "settings.json"


def hook_command() -> str:
    python = "python3" if os.name != "nt" else "python"
    return f'{python} "{SCRIPT_PATH}" hook'


PERMISSION_RULE = f"Edit({DATA_DIR_NAME}/**)"


def install(project, with_elders: bool) -> int:
    path = settings_path(project)
    settings = read_json(path, {}) if path.exists() else {}
    if path.exists():
        backup = path.with_name(f"settings.json.bak-good-endings-{datetime.now():%Y%m%d%H%M%S}")
        shutil.copy2(path, backup)
        print(f"Backed up your settings to {backup}")

    hooks = settings.setdefault("hooks", {})
    events = ["TeammateIdle", "TaskCompleted"] + (["SessionStart"] if with_elders else [])
    cmd = hook_command()
    for event in events:
        groups = hooks.setdefault(event, [])
        already = any("good_endings.py" in h.get("command", "")
                      for g in groups for h in g.get("hooks", []))
        if not already:
            groups.append({"hooks": [{"type": "command", "command": cmd}]})

    # Let teammates save their notes without a permission prompt. A prompt with
    # no lead to answer it is exactly how agents get stuck.
    allow = settings.setdefault("permissions", {}).setdefault("allow", [])
    if PERMISSION_RULE not in allow:
        allow.append(PERMISSION_RULE)

    write_json(path, settings)
    print(f"Good Endings installed in {path}")
    print(f"  Hooks added: {', '.join(events)}")
    print(f"  Teammates may write notes in {DATA_DIR_NAME}/ without asking.")
    print(f"  Tip: add '{DATA_DIR_NAME}/' to your project's .gitignore.")
    return 0


def uninstall(project) -> int:
    path = settings_path(project)
    if not path.exists():
        print(f"Nothing to remove: {path} doesn't exist.")
        return 0
    settings = read_json(path, {})
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        kept = []
        for group in hooks[event]:
            group_hooks = [h for h in group.get("hooks", [])
                           if "good_endings.py" not in h.get("command", "")]
            if group_hooks:
                group["hooks"] = group_hooks
                kept.append(group)
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    allow = settings.get("permissions", {}).get("allow")
    if isinstance(allow, list) and PERMISSION_RULE in allow:
        allow.remove(PERMISSION_RULE)
    write_json(path, settings)
    print(f"Good Endings removed from {path}. Your notes and reports were kept.")
    return 0


# --------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="good_endings.py",
        description="Good Endings: closure notes and clean shutdowns for Claude Code agent teams.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("install", help="add the hooks to your Claude Code settings")
    p.add_argument("--project", help="install for one project folder instead of everywhere")
    p.add_argument("--with-elders", action="store_true",
                   help="also show your chosen Elder Notes to new sessions")
    p = sub.add_parser("uninstall", help="remove the hooks")
    p.add_argument("--project")
    p = sub.add_parser("report", help="gather closure notes into one report")
    p.add_argument("--project", default=".")
    p.add_argument("--team")
    p = sub.add_parser("elders", help="collect notes left for whoever comes next")
    p.add_argument("--project", default=".")
    p = sub.add_parser("sweep", help="find and close leftover tmux teammates")
    p.add_argument("--close", action="store_true", help="actually close them (default: just look)")
    p.add_argument("--grace", type=int, default=120, help="seconds to wait for notes (default 120)")
    sub.add_parser("hook", help="used by Claude Code")
    sub.add_parser("version")

    args = parser.parse_args(argv)
    if args.command == "hook":
        return run_hook()
    if args.command == "install":
        return install(args.project, args.with_elders)
    if args.command == "uninstall":
        return uninstall(args.project)
    if args.command == "report":
        build_report(Path(args.project).resolve(), args.team)
        return 0
    if args.command == "elders":
        collect_elders(Path(args.project).resolve())
        return 0
    if args.command == "sweep":
        return sweep(args.close, args.grace)
    if args.command == "version":
        print(VERSION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
