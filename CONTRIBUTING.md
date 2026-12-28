# Contributing

Thanks for taking a look. This is a small repository, so the process is short.

## Before you start

- Open an issue first for anything larger than a typo: say what you want to change, what is in scope and what is not, and how we will know it works. Small fixes can go straight to a pull request.
- Security problems do not go in an issue. Use the private advisory form described in `SECURITY.md`.

## Making a change

1. Fork or branch from `main`. Use a short branch name that says what it does, such as `fix/broken-link` or `feat/export-csv`.
2. Keep commits small and give each one a clear imperative message: `fix:`, `feat:`, `docs:`, `test:` or `chore:`.
3. Do not mix unrelated changes in one pull request. If you spot something else, open a separate one.
4. Update the README or the docs when behaviour changes, and add or adjust a test where the repository has tests for that area.

## Pull request

- Link the issue it closes.
- Say what you changed, what you ran, and what you did not run. State the actual result of each check rather than "tests pass".
- Fill in the pull request template. If a section does not apply, say why instead of deleting it.

## Review and merge

- Every change goes through a pull request with green CI. Nothing is pushed directly to `main`.
- A reviewer may ask for changes; that is normal and not a rejection.
- Merges keep the commit history, so do not squash unless the maintainer asks.

## Conduct

Participation is covered by `CODE_OF_CONDUCT.md`. Reports go to the private channel described there, not to a public issue.
