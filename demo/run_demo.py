#!/usr/bin/env python3
"""
A safe practice run of Good Endings. No Claude Code needed.

It pretends to be Claude Code sending events to the hook, inside a throwaway
folder, so you can see exactly what a teammate would be asked and what the
report looks like. Nothing in your real settings is touched.

Run:  python3 demo/run_demo.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent / "good_endings.py"
work = Path(tempfile.mkdtemp(prefix="good-endings-demo-"))
fake_claude_home = work / "dot-claude"
project = work / "my-project"
project.mkdir(parents=True)
env = dict(os.environ, GOOD_ENDINGS_CLAUDE_HOME=str(fake_claude_home))
TEAM = "session-demo1234"


def send(event: dict) -> str:
    """Send one event to the hook, the way Claude Code would."""
    event = {"session_id": "demo1234", "cwd": str(project), "team_name": TEAM, **event}
    result = subprocess.run([sys.executable, str(KIT), "hook"], input=json.dumps(event),
                            capture_output=True, text=True, env=env)
    return result.stdout.strip()


def show(title: str, out: str) -> None:
    print(f"\n=== {title} ===")
    if not out:
        print("(hook stays quiet: the teammate goes idle normally)")
        return
    reply = json.loads(out)
    print("Hook keeps the teammate working one more step and says:\n")
    print(reply.get("reason") or reply)


# A tiny fake task list, like the one Claude Code keeps.
tasks_dir = fake_claude_home / "tasks" / TEAM
tasks_dir.mkdir(parents=True)
(tasks_dir / "1.json").write_text(json.dumps(
    {"id": "1", "subject": "Survey salmon data files", "status": "completed", "owner": "researcher"}))
(tasks_dir / "2.json").write_text(json.dumps(
    {"id": "2", "subject": "Draft the summary chart", "status": "pending", "owner": ""}))

# 1. The researcher finishes a task, then is about to go idle.
send({"hook_event_name": "TaskCompleted", "task_id": "1",
      "task_subject": "Survey salmon data files", "teammate_name": "researcher"})
out = send({"hook_event_name": "TeammateIdle", "teammate_name": "researcher"})
show("Researcher finished a task and is about to go idle", out)

# 2. The teammate writes its closure note (here we write it for the demo).
note = project / ".good-endings" / "notes" / TEAM / "researcher.md"
note.write_text("""## Done
Surveyed the 14 CSV files in data/raw; 3 have missing dates (listed in findings.md).

## Still open
Task 2 (summary chart) is unclaimed.

## Where things are
findings.md at the project root.

## For whoever comes next
The 2019 files use a different date format (day first). Check that before merging.
""")
time.sleep(0.05)

# 3. Next time it goes idle, it isn't asked again.
show("Same teammate goes idle again after writing its note",
     send({"hook_event_name": "TeammateIdle", "teammate_name": "researcher"}))

# 4. Ask happens only once even if the teammate ignores it.
send({"hook_event_name": "TeammateIdle", "teammate_name": "charter"})
show("A teammate that already got the request goes idle without writing a note",
     send({"hook_event_name": "TeammateIdle", "teammate_name": "charter"}))

# 5. The human gathers everything.
print("\n=== Gathering the report and Elder Notes ===")
subprocess.run([sys.executable, str(KIT), "report", "--project", str(project)], env=env)
subprocess.run([sys.executable, str(KIT), "elders", "--project", str(project)], env=env)
report = sorted((project / ".good-endings" / "reports").glob("*.md"))[-1]
print("\n--- report ---\n" + report.read_text())

# 6. Elder Notes reach a new session only after a human chooses them.
print("=== A new session starts, before any Elder Notes are chosen ===")
print(send({"hook_event_name": "SessionStart"}) or "(nothing shared)")
(project / ".good-endings" / "elders.md").write_text(
    "- The 2019 salmon files use day-first dates. Check before merging. (researcher)\n")
print("\n=== After the human copies one note into elders.md ===")
print(json.loads(send({"hook_event_name": "SessionStart"}))
      ["hookSpecificOutput"]["additionalContext"])

print(f"\nDemo files are in {work} (safe to delete).")
