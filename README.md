# papers-agent

A weekly literature-monitoring skill for AI/ML best practices in the life sciences:
DOME/reporting standards, research infrastructure, meta-research, templates and
guidelines, literature-focused meta-research, open science, big AI/ML
infrastructure, frontier models, and biological/scientific LLMs.

## What it does

Once a week it checks **Nature, Nature Methods, Nature Machine Intelligence,
Science, Bioinformatics, Nature Scientific Data, PLOS Computational Biology,
PLOS Biology, Nucleic Acids Research, Database (Oxford), EMBO Reports, The EMBO
Journal, Frontiers in Artificial Intelligence, and PNAS** for papers published
since the last run (PNAS also gets extra protein-structure / intrinsically
disordered protein criteria), plus anything by tracked authors (Rob Finn,
Alex Bateman, Patrick Aloy, Alan Bridge) in any journal or preprint server, filters them against the taxonomy in
[`references/topics.md`](references/topics.md), and:

- Writes `logs/<date>.md` — a dated, git-tracked record of DOI links for provenance.
- Reports the same list back as clickable `https://doi.org/...` links.

State (`state/state.json`) tracks the last run date and recently-seen DOIs, so each
run only queries the days since the previous run and never re-reports the same paper.

## How it's wired up

- `SKILL.md` — thin orchestrator (state → date window → fetch → delegate → report).
- `agents/paper-scout.md` — dedicated subagent that filters candidates and writes
  the log; runs on a cheap model since the task is mechanical.
- `scripts/fetch_recent_papers.py` — single combined Europe PMC API query per run
  (stdlib only, no dependencies).
- `scripts/state.py` — reads/updates `state/state.json`.

Symlinked into `~/.claude/skills/papers-agent` and `~/.claude/agents/paper-scout.md`
so both are available as a Claude Code skill/subagent from any session.

## Running it

No automation — run this yourself, roughly weekly. From within a Claude Code
session: `/papers-agent`, or just ask "check for new papers this week". Each run
commits and pushes the new log + updated state, so the history in git is the
provenance record.

## Editing the scope

- Journals: edit the `JOURNALS` list in `scripts/fetch_recent_papers.py`.
- Topics/relevance criteria: edit `references/topics.md` — no code changes needed.
