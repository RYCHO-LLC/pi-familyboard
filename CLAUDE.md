# Family Board — instructions for Claude Code

## What this is
A DIY family wall calendar on a Raspberry Pi 5 with a SunFounder 10.1 in touchscreen (1280 x 800, HDMI + USB touch).
Full spec: `docs/PROJECT_BRIEF.md`. Step list: `docs/BUILD_PLAN.md`. Read both at the start of every session.

## How we work (Ryan stays in the loop)
1. Work on exactly one step from `docs/BUILD_PLAN.md` at a time: the first unchecked one, unless Ryan names another.
2. Before starting a step, say in a few lines: what the step does, which files you will create or change, and anything Ryan must do by hand (on the Pi, in a browser, with a cable). Then stop and wait for Ryan to say go.
3. Do the work. Keep changes inside that step's scope; if you spot something for a later step, note it instead of doing it.
4. Finish with exactly how to verify it (commands to run, what to look at, expected output). Stop and wait for Ryan to report back.
5. Only after Ryan confirms: tick the box in `docs/BUILD_PLAN.md`, make one git commit for the step, and suggest the next step. Do not start it.
6. If a step fails, debug with Ryan before moving on. Never skip ahead.

## Things Ryan does by hand
- Anything physical, anything on the Pi's own keyboard or screen, and anything in a web console (Google Cloud, Apple ID, Anthropic Console, Signal app).
- For commands on the Pi, give them as a copy-paste block and say what output to send back.
- Claude Code runs on the Mac in this folder. Do not assume it can reach the Pi unless a working deploy path (step 0.5) exists.

## Secrets
- Never ask Ryan to paste passwords, tokens or API keys into chat. He puts them in `.env` (on the Pi and/or Mac) himself; you only reference variable names from `.env.example`.
- `.env`, tokens and Signal data are never committed. Keep `.gitignore` covering them.

## Fixed contracts (change only with Ryan's approval)
- The Signal action schema, intents and reply formats in the brief, section 5. Every bot reply starts with `[Pi-Family Board]` on its own line (was `Board:` until step 4.5).
- The data model in the brief, section 4.
- Security rules in the brief, section 6: no inbound access, UI on localhost only, nothing exposed to the internet.

## Tech choices
- Backend: Python 3, FastAPI, SQLite, pytest. Front end: React (Vite) + Motion, designed for exactly 1280 x 800, touch first.
- Animate only transform and opacity; at most one backdrop-filter layer.
- Signal: signal-cli-rest-api in Docker, linked as a secondary device on Ryan's account.
- Prefer well-maintained libraries; ask before adding a heavy dependency.
- Before relying on any API detail that may have changed (Google, iCloud, Signal, Claude API, Raspberry Pi OS), check current docs rather than memory.

## Style
- Plain explanations; Ryan is building this as a weekend project and wants to understand each step.
- Small commits, one per step, message `step X.Y: <what>`.
