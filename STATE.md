# State

- **Date:** 2026-12-09
- **Current phase:** Phase 1, tasks 1–4 of 10 done
- **Last done (task 4):** Facebook connection on Graph API v26.0 (v21.0 is removed on 2027-01-21):
  connect flow, health check, `itposts connect / pages / check`. The owner's real-Page test passed on
  Windows: Page connected, `check` OK with no warnings. Fixed during the test (v0.1.1): the classic
  PowerShell console doesn't paste into hidden prompts, so secrets are read from the clipboard on Enter.
- **Owner's setup:** Facebook app "It Post For You" (use case "Manage everything on your Page",
  development mode, no business portfolio); one Page connected. Tokens live in Credential Manager.
- **Next step:** task 5 (publishers: photo, text, feed video, Reel, photo/video Story, with optional
  title + description). Check Meta's current limits for Reels/Stories first. The real posting test
  will use the owner's connected Page.
- **Notes for the setup wizard (Phase 2):** Meta's app creation is now use-case based: Create app →
  name + email → Use cases → filter "Content management" → "Manage everything on your Page" →
  Business: none → Create. The three permissions show "Ready for testing" by default. Don't publish
  the app or become a Tech Provider. Explorer: "Get User Access Token" + the three permissions.
