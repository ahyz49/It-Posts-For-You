# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, task 1 of 10 done
- **Last done:** Plan approved. Added an optional title + description for photos/videos (feed: post
  text; Story: drawn on the image). Windows-only and English confirmed. The old Windows quote
  poster is kept in `legacy/fb-poster/` for reference; its render code will be reused for quote cards.
- **Last done (task 1):** package skeleton (`src/itposts`), `itposts --version` command, pytest + ruff,
  GitHub Actions CI for Windows + Linux. Lint and tests pass locally.
- **Blocked:** pushing. The Claude GitHub App lacks access to the repo, so commits are local only and the
  CI has not run yet.
- **Next step:** owner fixes GitHub access → push and confirm CI is green; then task 2 (data model).
- **Open questions:** a test Facebook Page for real posting tests (needed at task 5).
