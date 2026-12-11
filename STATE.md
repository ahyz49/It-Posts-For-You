# State

- **Date:** 2026-12-10
- **Current phase:** Phase 4 (friend beta); Phase 3 complete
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
- **Last done (task 7, code):** quote cards + Story title/description drawn on photos and videos
  (`cards.py`, `prepare.py`, `itposts quote / brand`, `post-now --quote`). v0.4.0.
  The owner's real test passed (quote cards and Story text posted fine).
- **Last done (task 8):** scheduler (`scheduler.py`, `events.py`, DB schema v2). Tested with a fake
  clock only; the real end-to-end test comes with task 10 (`itposts run`). v0.5.0.
- **Waiting on owner:** nothing.
- **Last done (task 9):** event stream (`events.py`, DB schema v3 `events`, `itposts log`). v0.6.0.
- **Last done (task 10, code):** `itposts run` (scheduler loop, Windows notifications, single
  instance), `itposts dry-run`, and `queue / add / slot / schedule` commands. v0.7.0.
  The owner's end-to-end test passed (posted by itself on schedule, notification shown).
- **Waiting on owner:** nothing. (Reminder: they removed the test slot with `itposts slot remove`.)
- **Last done (Phase 2 task 1, code):** app shell (`py -m itposts.app`): PySide6 window, sidebar with
  7 placeholder screens, icon, remembered size/screen (`window.ini`), single instance (QLocalServer),
  SQLite WAL + busy timeout. v0.8.0; v0.8.1 fixed bring-to-front on Windows (focus rules). Owner's test passed.
- **Last done (Phase 2 task 2, code):** background posting in a worker thread + tray icon (Open /
  Pause / Quit), close-to-tray, Home screen (status, next 5 posts, what needs you). v0.9.0.
  Owner's test passed (posted from the tray, pause/resume, quit).
- **Last done (Phase 2 task 3, code):** Pages screen (health checked in the background when opened
  if over 1 h old, and with Check again; on/off; remove keeps history; reconnect explains
  `itposts connect`). v0.10.0. Owner's test passed (real Page: Working).
- **Last done (Phase 2 task 4, code):** setup wizard (welcome, create app, App ID + Secret, token,
  pick Pages, check). v0.11.0. Owner reconnected their real Page with it (saved secret reused): working.
- **Last done (Phase 2 task 5):** Library screen (queues; add files by button or drag-and-drop,
  copied in the background; thumbnails; text/quote dialogs; edit title/description; reorder;
  delete; already posted). v0.12.0; owner's test passed. v0.12.1: square tiles, status clears on queue change.
- **Last done (Phase 2 task 6):** Preview window (Library → pick an item → Preview…): post type
  choice, the picture as posted (videos: one shaped frame), post text, size/length, list of changes.
  v0.13.0. Owner's test passed.
- **Last done (Phase 2 task 7):** Schedule screen (weekly times + one-off posts). v0.14.0.
  Owner's test passed (real schedule set up).
- **Last done (Phase 2 task 8):** Upcoming screen (skip / undo / post now / edit / preview;
  recent posts with Facebook links). v0.15.0. Owner's test passed.
- **Last done (Phase 2 task 9):** Activity + Settings screens, start with Windows (Run entry,
  `--background`), pop-up for every post. v0.16.0. Owner's test passed.
- **Last done (Phase 2 task 10, code):** polish (plain-language errors, crash catcher, keyboard
  shortcuts with F1 list, empty-list hints, Tab order) and the walkthrough guide
  `docs/testing/06-desktop-app.md`. v0.17.0.
- **Phase 2 done:** the owner ran the walkthrough start to finish and it passed. ROADMAP Phase 2 ticked.
- **Current work:** Phase 3 (installer and updates), 7 tasks in PLANNING.md; the owner asked to plan
  and build it in one go, then test once at the end.
- **Last done (Phase 3, code):** built app + self-test, licence notices, per-user installer
  (tested on GitHub's Windows: install, update while running, uninstall), edition/feature switches,
  update checker, release workflow, friend guide, owner's test `docs/testing/07-installer.md`.
  Version 0.20.0. This session can't push tags (the git proxy refuses them), so the release
  workflow also has a "Run workflow" button on main that makes the tag itself.
- **Released:** 0.20.0 is on GitHub Releases (Setup.exe 62 MB), published by the owner with
  Run workflow on 2026-12-10; the app's update checker sees it.
- **Phase 3 done:** the owner ran `docs/testing/07-installer.md` on their PC and it passed
  (2026-12-10). PLANNING Phase 3 and ROADMAP Phase 3 ticked.
- **Phase 4 planned (2026-12-10):** friend beta, 8 tasks in PLANNING.md. Decided: friends use the
  owner's Meta app as Testers; the App ID + secret reach them as a private invite code.
- **Last done (Phase 4 tasks 2–6, code):** invite codes, Settings → Invite a friend, the wizard's
  invite-code route, problem reports, owner's beta guide + log, friend guide; Settings scrolls on
  small screens. Version 0.21.0.
- **Owner:** Windows 10 (so a Windows 11 friend is wanted).
- **2026-12-11 owner's test so far:** one-off photo posted at 13:10 ✔; app switched to Live, post
  public ✔; Page still ✔ Working; 0.21.0 released and installed by hand (0.20.0's Check now was
  covered by the overlapping preview, fixed in 0.21.0); 0.21.0's Check now got *GitHub answered
  403* (the API's 60-an-hour limit per shared internet address) → 0.21.1 falls back to the
  releases page's redirect. Next: publish 0.21.1, then the invite-code steps of 08.
- **Finding (2026-12-11, task 1):** a photo posted by the app at 13:10 shows on the Page for the
  owner ("Published by It Post For You", Public) but is **hidden when logged out**: Meta hides
  data made by a Development-mode app from everyone without a role on the app. Fix being tried:
  switch the owner's Meta app to **Live** (Privacy Policy URL: docs/privacy-policy.md on GitHub).
  **Done 2026-12-11 13:25: the app is Live and the 13:10 post is visible logged out.** The wizard's
  "don't switch to Live" advice must change for everyone (own-app route too).
- **Waiting on owner:** task 1 (are the app's posts visible to the public while the Meta app is in
  development mode? how many friends?), then publishing 0.21.0 (Actions → Release → Run workflow)
  and running `docs/testing/08-friend-beta.md` (task 7).
- **Next step:** the owner's answers and test; then the two-week beta (task 8).
- **Owner reminder:** an old daily 17:45 photo test slot (queue 'Test') was still on; told them to remove it.
- **Network:** this cloud session now uses the personal environment "it-posts-for-you", which also
  allows developers.facebook.com (Meta's docs; they have plain-text versions at
  developers.facebook.com/documentation/<path>.md).
- **Notes for the setup wizard (Phase 2):** Meta's app creation is now use-case based: Create app →
  name + email → Use cases → filter "Content management" → "Manage everything on your Page" →
  Business: none → Create. The three permissions show "Ready for testing" by default. Don't publish
  the app or become a Tech Provider. Explorer: "Get User Access Token" + the three permissions.
