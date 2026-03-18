---
name: gitlab-comments-todo
description: Use this skill when you need to pull GitLab merge request comments or discussions and turn them into a local `todo.md` file with actionable issue entries. Use it for MR review triage, unresolved comment tracking, or when the user asks to collect GitLab feedback into a task list.
---

# GitLab Comments Todo

## Overview

This skill pulls GitLab merge request discussions through the GitLab API and writes them into a local `todo.md` file. Each entry includes the original comment, an actionable issue summary, status, and file/line metadata when GitLab provides it.

## When To Use

Use this skill when the user wants to:
- collect GitLab MR comments into `todo.md`
- track unresolved review feedback locally
- turn review discussions into implementation tasks

Do not use this skill for GitHub, plain commit comments, or when the user only wants a verbal summary without creating a file.

## Inputs

Prefer one of these:
- a full GitLab MR URL like `https://gitlab.example.com/group/project/-/merge_requests/123`
- an MR IID like `123`

The script expects a GitLab token in `GITLAB_TOKEN` or `GITLAB_PRIVATE_TOKEN`.

Optional overrides:
- `GITLAB_HOST` when the remote host is not the API host you want
- `GITLAB_PROJECT_PATH` when project discovery from `git remote origin` is not enough

## Workflow

1. Confirm the repo has a GitLab remote, or use explicit host/project inputs.
2. Run `scripts/gitlab_comments_to_todo.py` with the MR URL or IID.
3. Review the generated `todo.md`.
4. If the user wants, continue by fixing the items in `todo.md`.

## Commands

From the current repo:

```bash
python3 ~/.codex/skills/gitlab-comments-todo/scripts/gitlab_comments_to_todo.py \
  --mr https://gitlab.path.com.tr/group/project/-/merge_requests/123
```

With explicit project path:

```bash
GITLAB_TOKEN=... python3 ~/.codex/skills/gitlab-comments-todo/scripts/gitlab_comments_to_todo.py \
  --host https://gitlab.path.com.tr \
  --project web-projects/geely-poland-dealer \
  --mr 123
```

## Output

The script writes `todo.md` in the current working directory by default.

Sections:
- MR metadata
- unresolved issues
- resolved or informational comments

Each item includes:
- status
- file and line when available
- original GitLab comment
- a short actionable issue summary

## Notes

- The script uses GitLab MR discussions, not only flat notes, so threaded review comments are preserved.
- Actionable issue text is heuristic and intentionally simple. It is a local planning file, not a source of truth.
- If the user wants extra formatting, patch the script rather than rewriting the process in chat.
