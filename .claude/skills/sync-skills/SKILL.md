---
name: sync-skills
description: Bring skills updated on claude.ai into this repo, test and release them. Use when the user says "/sync-skills", "sync skills", or asks which skills need updating on GitHub.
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
4. Test: `uv venv` (no `uv`: `python3 -m venv`) outside the repo, install `<skill>/scripts/requirements.txt` if present, then in the skill folder `python -m unittest discover -s tests`. A failure stops that skill. No tests: say so.
5. Report changed files, test results, each skill's next version (`vMAJOR.MINOR`) and the next plugin version (minor after the latest `bixl-skills-v*` tag). The repo is public: name every new CAD, spreadsheet or other binary file. **Wait for the user's OK.**
6. For each pulled skill, set its next version in the `SKILL.md` description stamp (`vX.Y · `) and in `agents/openai.yaml` `short_description`, if it has one. The pulled `SKILL.md` may carry an old stamp.
7. Commit all pulled skills, then release the plugin **once**: `./release.sh <plugin-version> "<notes>"`, notes naming each changed skill. It builds the zip, sets the version in `.claude-plugin/plugin.json`, updates the README, pushes and publishes. Colleagues on the marketplace update only when that version changes. A new skill folder must also be added to the `skills` list in `.claude-plugin/plugin.json`, or the build stops.
   - **Run `release.sh` only if `uname` says `Darwin` (the Mac).** Anywhere else (cloud), or if it failed, let GitHub build it. Never try it in the cloud: it pushes the tag before publishing, which can leave a half release.
     1. Write the notes to `.github/plugin-releases/<plugin-version>.md`, commit, and `git push origin main` (only `main` triggers the build).
     2. Watch `gh run list --workflow release`, then confirm with `gh release view bixl-skills-v<plugin-version>`.
     3. `git pull --ff-only` (the workflow commits the README link back).
   - If the push to `main` is refused, stop and tell the user. If `release.sh` left a tag behind, do not delete or move it.

Change nothing else in `agents/openai.yaml`.
