# Agent guide

- Use the installed Dex skills in `.agents/skills/{explore,transform,maintain}/SKILL.md`. Run the engine with `uv run --frozen dex ...` (pinned in `pyproject.toml`).
- Explore before writing SQL against any table you have not profiled in this session.
- Change models and the semantic layer through `dex transform plan` / `apply`, never by hand-editing several files at once. Save the envelopes you rely on under `.dex/review/`.
- Definitions are locked in the master-plan issue (label `plan`). Do not invent a policy; if one is missing, ask.
- Each phase issue is closed by its own PR, which adds its `docs/requests/NNN-*.md` and its `.dex/review/` evidence.
