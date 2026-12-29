# Changelog

## Unreleased

- Security: opening smiths in a folder no longer runs Python files from that folder.
- Security: reading the git status no longer runs the `core.fsmonitor` program a folder sets, and waits
  until Claude has started there.
- Names with control characters can no longer disturb the forms.
- Agents open in the right place when the folder name has a `#`.

## 0.1.0

First version: sidebar, context and plan metrics, account scan, sessions from other tabs, notifications, git worktrees, themes and session restore.
