# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, tasks 1–4 done; task 5 built, waiting for the real posting test
- **Last done (task 4):** Facebook connection (built on Graph API v26.0, moved to v27.0 in task 5; v21.0 is removed on 2027-01-21):
  connect flow, health check, `itposts connect / pages / check`. The owner's real-Page test passed on
  Windows: Page connected, `check` OK with no warnings. Fixed during the test (v0.1.1): the classic
  PowerShell console doesn't paste into hidden prompts, so secrets are read from the clipboard on Enter.
- **Owner's setup:** Facebook app "It Post For You" (use case "Manage everything on your Page",
  development mode, no business portfolio); one Page connected. Tokens live in Credential Manager.
- **Last done (task 5, code):** publishers for photo, text, feed video, Reel, photo Story and video
  Story, with optional title + description; `itposts post-now`; Graph API v27.0. 101 tests pass. v0.2.0.
- **Waiting on owner:** `docs/testing/02-post-each-type.md` (six real posts with sample media).
- **Next step:** after that test, tick task 5; then task 6 (media fixer).
- **Network:** this cloud session now uses the personal environment "it-posts-for-you", which also
  allows developers.facebook.com (Meta's docs; they have plain-text versions at
  developers.facebook.com/documentation/<path>.md).
- **Notes for the setup wizard (Phase 2):** Meta's app creation is now use-case based: Create app →
  name + email → Use cases → filter "Content management" → "Manage everything on your Page" →
  Business: none → Create. The three permissions show "Ready for testing" by default. Don't publish
  the app or become a Tech Provider. Explorer: "Get User Access Token" + the three permissions.
