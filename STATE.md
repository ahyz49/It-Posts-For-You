# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, tasks 1–3 of 10 done
- **Last done:** Plan approved. Added an optional title + description for photos/videos (feed: post
  text; Story: drawn on the image). Windows-only and English confirmed. The old Windows quote
  poster is kept in `legacy/fb-poster/` for reference; its render code will be reused for quote cards.
- **Last done (task 1):** package skeleton (`src/itposts`), `itposts --version` command, pytest + ruff,
  GitHub Actions CI for Windows + Linux. CI is green on both.
- **Last done (task 2):** SQLite storage (`src/itposts/db.py`) for pages, queues, content items
  (with optional title/description), weekly slots for several pages, calendar posts and post history,
  with in-place upgrades and double-post protection. 25 tests pass.
- **Last done (task 3):** app folder `%LOCALAPPDATA%\ITPostsForYou` with settings.json; Page tokens
  and the app secret in Windows Credential Manager; a log that hides secrets. 37 tests pass.
- **Next step:** task 4 (Facebook connection: tokens → Pages → health check).
- **Open questions:** a test Facebook Page for real posting tests (needed at task 5).
