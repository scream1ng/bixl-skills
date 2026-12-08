---
name: sync-skills
description: Bring skills updated on claude.ai into this repo, test them and publish a new plugin version. Use when the user says "/sync-skills", "sync skills", or asks which skills need updating on GitHub.
---

claude.ai is the master; GitHub follows. Run from the repo root. First `git fetch --tags origin main` (plus `git fetch --unshallow` if `git rev-parse --is-shallow-repository` says `true`; `compare.py` needs full history and tags), then `git switch main` and `git pull --ff-only`. Stop if dirty or any of these fails.

1. `python3 .claude/skills/sync-skills/compare.py` (read-only). The synced copy refreshes with the session: if the user just updated claude.ai and nothing shows, say to start a new session.
   - It checks every synced copy of the plugin. If they differ it stops: show the user its output and ask which copy is current. Never choose yourself. Then add `--copy <dir>` with their choice to every `compare.py` call.
2. Per skill:
   - `PULL`: continue.
   - `STOP`: both sides differ. Show the diff, change nothing for that skill, ask.
   - `REPO AHEAD`: tell the user to upload it to claude.ai. `missing` files: ask, never delete.
   - `not on claude.ai`: report only. Skills only on claude.ai are not added.
3. `compare.py --apply <skill>`, then read `git diff`. The script cannot see an edit made on an older base: if any line or feature is removed, check `git log -S` and stop if it undoes repo work.
4. Test: `uv venv` (no `uv`: `python3 -m venv`) outside the repo, install `skills/<skill>/scripts/requirements.txt` if present, then in `skills/<skill>` `python -m unittest discover -s tests`. A failure stops that skill. No tests: say so.
5. Report changed files, test results, each skill's next version (`vMAJOR.MINOR`) and the next plugin version (minor after the latest `bixl-skills-v*` tag). The repo is public: name every new CAD, spreadsheet or other binary file. **Wait for the user's OK.**
6. For each pulled skill, set its next version in the `SKILL.md` description stamp (`vX.Y · `) and in `agents/openai.yaml` `short_description`, if it has one, and in the README's skill table Version column. The pulled `SKILL.md` may carry an old stamp.
7. Set `"version": "<plugin-version>.0"` in `.claude-plugin/plugin.json`. Commit it with all pulled skills, the message naming each changed skill. Then `git tag -a bixl-skills-v<plugin-version> -m "<same notes>"` and `git push origin main bixl-skills-v<plugin-version>`. Colleagues on the marketplace update only when that version changes. The tag is the next base for `compare.py`.
   - If the push to `main` is refused, stop and tell the user. Never delete or move a pushed tag.

Change nothing else in `agents/openai.yaml`.
