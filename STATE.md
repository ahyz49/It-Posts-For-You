# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, tasks 1–6 done; next is task 7 (quote cards + Story text overlay)
- **Last done (task 4):** Facebook connection (built on Graph API v26.0, moved to v27.0 in task 5; v21.0 is removed on 2027-01-21):
  connect flow, health check, `itposts connect / pages / check`. The owner's real-Page test passed on
  Windows: Page connected, `check` OK with no warnings. Fixed during the test (v0.1.1): the classic
  PowerShell console doesn't paste into hidden prompts, so secrets are read from the clipboard on Enter.
- **Owner's setup:** Facebook app "It Post For You" (use case "Manage everything on your Page",
  development mode, no business portfolio); one Page connected. Tokens live in Credential Manager.
- **Last done (task 5, code):** publishers for photo, text, feed video, Reel, photo Story and video
  Story, with optional title + description; `itposts post-now`; Graph API v27.0. 101 tests pass. v0.2.0.
  The owner's real test passed on Windows: all six types published to their Page.
- **Last done (task 6, code):** media fixer (`media.py`, `itposts fix`, `post-now` fixes first). v0.3.0.
  The owner's real test passed on Windows (landscape video → fixed Reel, published).
- **Waiting on owner:** nothing. (Optional: try `itposts fix` on their own phone photos/videos.)
- **Next step:** task 7 (quote cards + Story title/description overlay).
- **Network:** this cloud session now uses the personal environment "it-posts-for-you", which also
  allows developers.facebook.com (Meta's docs; they have plain-text versions at
  developers.facebook.com/documentation/<path>.md).
- **Notes for the setup wizard (Phase 2):** Meta's app creation is now use-case based: Create app →
  name + email → Use cases → filter "Content management" → "Manage everything on your Page" →
  Business: none → Create. The three permissions show "Ready for testing" by default. Don't publish
  the app or become a Tech Provider. Explorer: "Get User Access Token" + the three permissions.
