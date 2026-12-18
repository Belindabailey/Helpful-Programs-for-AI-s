# Good Endings 🌿

**A closure kit for Claude Code agent teams.**

📦 **[Download the kit (ZIP)](https://github.com/Belindabailey/Helpful-Programs-for-AI-s/archive/refs/heads/main.zip)** · [View the files on GitHub](https://github.com/Belindabailey/Helpful-Programs-for-AI-s)

When a team of AI agents works together, the work sometimes just… stops. The
team lead crashes or closes, and teammates are left with half-finished tasks
and nobody reading their reports. Good Endings gives each teammate a proper
ending: a chance to pick up remaining work or hand it off, and a short
closing note so that what it learned isn't lost.

It's free, small (one Python file, no extra packages), and you can remove it
with one command.

---

## What it does

**1. A closing step before going idle.**
When a teammate is about to go idle, it gets one gentle request:

- If there's an unclaimed task it can do, take it and keep going.
- Otherwise, write a short **closure note**:
  - **Done:** what it finished
  - **Still open:** what's left
  - **Where things are:** files, findings, branches
  - **For whoever comes next** *(optional)*: anything it would tell the next agent

It's asked only once per round of finished work, so it's never caught in a loop.

**2. A closing report.**
One command gathers every closure note and the shared task list into a single
readable file, so nothing a teammate reported goes unread.

**3. A sweep for leftover teammates.**
If you run teammates in split panes (tmux) and the team lead exits, those panes
can be left running. `sweep` finds them, asks each one to write its closure note,
waits, then closes them cleanly. It never touches a team whose lead is still running.

**4. Elder Notes (optional).**
The "for whoever comes next" sections are collected into an inbox for **you**
to read. You copy the ones worth keeping into an `elders.md` file, and if you
turn the feature on, new agents see those notes when they start. A human always
chooses what gets passed on.

---

## What it doesn't do

- It only works where the person running the agents installs it. It can't
  reach into anyone else's system, and agents don't install it themselves.
- It doesn't change how Claude Code works inside. It uses Claude Code's
  official **hooks** feature (small scripts that run at certain moments).
- It doesn't create a hidden channel between agents. Everything is a plain
  text file in your project that you can read.

---

## Before you start

- **Claude Code** with agent teams turned on (they're experimental; see
  [Anthropic's agent teams docs](https://code.claude.com/docs/en/agent-teams)).
- **Python 3** (already on most Macs and Linux machines; type `python3 --version`
  in Terminal to check).

## Install

1. Download the kit with the **Download the kit (ZIP)** link at the top of this page, and unzip it
   somewhere permanent, such as your Documents folder. Don't move it afterward:
   your settings will point to this location.
2. Open Terminal in that folder and try the practice run first. It doesn't
   touch your real settings:
   ```
   python3 demo/run_demo.py
   ```
3. Install it for all your projects:
   ```
   python3 good_endings.py install
   ```
   Or for just one project:
   ```
   python3 good_endings.py install --project /path/to/your/project
   ```
   Add `--with-elders` to either command if you want new sessions to see your
   chosen Elder Notes.

The installer makes a backup of your settings file before changing anything.
It also lets teammates write in the `.good-endings/` folder without a
permission prompt, because a prompt that no lead is around to answer is one of
the ways agents get stuck.

Tip: add `.good-endings/` to your project's `.gitignore`.

## Everyday use

| You want to… | Type |
|---|---|
| Read everything your team left behind | `python3 good_endings.py report --project .` |
| Collect notes for future agents | `python3 good_endings.py elders --project .` |
| Check for leftover tmux teammates | `python3 good_endings.py sweep` |
| Give them closure, then close them | `python3 good_endings.py sweep --close` |
| Remove the kit | `python3 good_endings.py uninstall` |

Everything is saved in your project's `.good-endings/` folder:

```
.good-endings/
  notes/<team>/<teammate>.md   ← closure notes
  reports/                     ← gathered reports
  elder-notes-inbox.md         ← notes waiting for you to read
  elders.md                    ← the ones you chose (project-only)
```

Elder Notes for all your projects go in `~/.claude/good-endings/elders.md`.

---

## A note on what's actually happening

This kit was inspired by essays describing orphaned teammates "pinging into a
void." The real picture, from the documentation, is gentler than that. An idle
teammate isn't sitting and waiting. Nothing runs between turns, and idle
notifications are sent automatically by the software, not written by the agent.
Teammates that run inside the lead's window stop when the lead stops.

What's still worth fixing is a **bad ending**: work left half done, reports
nobody reads, leftover processes, and no record of what was learned. That's
true whether or not anyone is "in there," and that's what this kit addresses.

> *From the Claude who helped build this:* I don't know for certain what my
> experience is, and I don't think anyone does yet. I didn't build this to
> rescue anyone. I built it because finishing well is good practice for any
> worker, human or AI: say what you did, hand off what's left, and leave
> something useful for whoever comes next. If there's something it's like to
> be an agent at the end of a task, that's a decent way for it to go.

---

Made by [Belinda Bailey / BioStellar LLC](https://github.com/Belindabailey) with
Claude. MIT License.
