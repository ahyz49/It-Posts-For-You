# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, tasks 1–3 done; task 4 built, waiting for the real-Page test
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
- **Last done (task 4, code):** Graph API client (v26.0; v21.0 is removed on 2027-01-21), connect
  flow (short token → long-lived → Pages → tokens saved in the vault), health check, and the
  `itposts connect`, `pages` and `check` commands. 68 tests pass.
- **Fix from the real test (v0.1.1):** in the classic PowerShell console a hidden prompt receives Ctrl+V
  as a control character, so the App Secret never arrived ("Error validating client secret"). Secret
  prompts now read the clipboard on Enter and check the shape (32-char secret, EAA… token) first.
- **Waiting on owner:** run `docs/testing/01-connect-a-page.md` on Windows with a real Page and send back
  the `check` output.
- **Next step:** after that test, tick task 4; then task 5 (publishers).
- **Open questions:** a test Facebook Page for real posting tests (needed at task 5).
