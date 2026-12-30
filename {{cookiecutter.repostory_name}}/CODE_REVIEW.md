# Code review

What every review of this repository checks, by a person or an agent. A review covers the change itself and, on every review, the checks below, including files the change does not touch. The rules these checks enforce live in [AGENTS.md](AGENTS.md) and [engineering-standards.md](engineering-standards.md); this file says what a reviewer looks at.

## Problems outside the change

A problem the change did not cause, such as a story that was already false, does not block the change. Report it separately, marked as outside this change, and ask a human whether to fix it in the same pull request or in a separate task.

## User stories

If [USER_STORIES.md](USER_STORIES.md) exists, read all of it and compare it with the code, [README.md](README.md) and the rules in [AGENTS.md](AGENTS.md#user-stories). Report:

- **False claims:** a story or acceptance criterion promises behaviour that the code does not have, no longer has, or has differently.
- **Content that does not belong there:** setup, configuration, deployment, operations, CLI or API reference, implementation detail, internal jobs nobody notices, facts restated from README.md, and notes about removed or retired things.
- **Stale or missing stories:** the change adds, changes or removes what a story promises without updating that story, or it edits USER_STORIES.md for a change that AGENTS.md says leaves the file alone.
- **Form:** a story that does not follow "As a <role>, I can <outcome>, so that <benefit>", has more than about five acceptance criteria, or does not fit on one screen.

If the project has users but USER_STORIES.md is missing or empty, say so.

## Documentation

README.md and `docs/` describe what exists now. Report claims that no code in the current tree backs, and notes that something was removed, retired, renamed or replaced.

## Project checks

<!-- Checks specific to this project go here, for example a guided UI tour that must match the features it shows. -->
