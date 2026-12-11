# Phase 4: Friend beta (current)

**Goal:** 2–3 friends install the app, connect their own Pages through the owner's Facebook app
using a private invite code, run it for two weeks, and every problem they hit is fixed and released.

**How it fits together:** the owner adds each friend as a **Tester** on the owner's Meta app
(App Roles; testers can't change the app's settings) and gives them an **invite code**: one line
made by the owner's copy of the app that holds the App ID and App Secret. The friend pastes it into
the wizard, which skips "create your app" and the ID/secret step and goes straight to the token
step. Facebook only gives a long-lasting Page connection when the App Secret is sent with the
token, so the secret has to reach the friend; the code just makes that one paste instead of two.
Fixes during the beta go out as GitHub Releases, which the friends' copies announce.

**Decided (2026-12-10):** friends use the owner's app (not their own); the secret travels as a
private invite code.

## Tasks
- [ ] 1. **Pre-flight checks (owner, no code):** *(Windows 10 noted 2026-12-10. (a) done
  2026-12-11: a post made at 13:10 was hidden when logged out, because the Meta app was in
  Development mode; the owner switched the app to Live (privacy policy `docs/privacy-policy.md`),
  the post became public and the Page connection still checks ✔ Working. The wizard and guides now
  say to go Live. Still open: (c) the friends.)* (a) open one
  post the app made on your Page in a private/incognito window while logged out: it must be visible to the public (Meta says data an
  app makes in development mode can be visible only to people with a role on the app; if your posts
  are hidden, stop: the plan changes). (b) Note which Windows version you have (10 or 11) so one
  friend can cover the other. (c) Pick the 2–3 friends and check each has a Facebook account that
  manages their Page.
  *Verify:* you tell me "visible", your Windows version, and how many friends.
- [x] 2. **Invite codes:** `itposts/invite.py`: `make(app_id, secret, from_name)` →
  `ITPOSTS-INVITE-1:<base64url JSON>.<checksum>`; `read(code)` → (app_id, secret, from_name) or a
  plain error ("This code is incomplete: ask for it again"); tolerant of spaces/line breaks from
  chat apps; the secret is registered with the log redactor on both sides and never logged; the
  code itself is treated as a secret (redacted too).
  *Verify:* unit tests: round trip, cut-off code, typo (checksum), wrong prefix, extra spaces,
  redaction in log output.
  *Done (code):* `itposts/invite.py`, log redacts `ITPOSTS-INVITE-1:…` even when not registered;
  `tests/test_invite.py`.
- [x] 3. **"Invite a friend" in Settings:** a button (enabled only when a Page is connected and
  the App Secret is in Credential Manager) opens a dialog: what the code gives away and to whom
  only, the code in a hidden box with **Show** and **Copy**, the clipboard cleared after 2 minutes
  if it still holds the code, and the 3 steps for you (add them as Tester in App Roles, send the
  code privately, delete the message once they're connected).
  *Verify:* pytest-qt tests (disabled without a secret; copy puts the code on the clipboard and it's
  cleared by the timer; nothing secret in the log); by hand on Linux offscreen screenshot.
  *Done (code):* `app/invite_dialog.py`, Settings → Friends. The secret is read from Credential
  Manager only when the button is clicked (not on every refresh). Friends who joined with a code
  can't pass it on (`settings.invited_by`). Settings now scrolls: it had grown taller than a
  768-pixel screen.
- [x] 4. **Wizard "I have an invite code" path:** Welcome page offers "Use an invite code from a
  friend" next to "Make my own Facebook app"; an Invite page reads the code (plain errors), fills in
  the App ID and secret, says whose app it is, and jumps to the token step; the token step's text
  for invited friends: accept the Tester invitation (developers.facebook.com → Requests), register
  as a Meta developer if Facebook asks (free), choose the owner's app in Graph API Explorer. Reset
  and reconnect from the Pages screen work the same way.
  *Verify:* pytest-qt tests for both paths and every bad code; existing wizard tests still pass.
  *Done (code):* Welcome has three choices; `InvitePage` → token step with the owner's name; the
  wizard saves `invited_by` and clears it when the user switches to their own app.
- [x] 5. **Problem report:** Settings → Help → **Save a problem report** writes
  `IT-Posts-problem-report-<date>.zip` to the Desktop and shows it in Explorer: the last 7 days of
  logs (already redacted, redacted again), `crash.log`, app and Windows version, settings.json (no
  secrets live there), counts of Pages/queues/items/slots and the last 50 activity lines, and the
  self-test result. Nothing is sent anywhere; the friend sends the file to the owner themselves.
  *Verify:* tests build a report from a fake home with a planted token and App Secret and check
  neither appears anywhere in the zip; the zip opens.
  *Done (code):* `itposts/report.py`; button in Settings → About. The self-test isn't run from
  inside the app (it swaps the data folder, unsafe while posting runs); quick checks (database,
  ffmpeg, HEIC) instead.
- [x] 6. **Guides and release 0.21.0:** `docs/beta/owner.md` (adding a Tester in App Roles, making
  and sending the invite code, what to ask friends for when something breaks, the two-week
  check-in list, what to do after the beta); `docs/friend-guide.md` gets the invite-code route
  (and loses "never send your secret to whoever gave you this app" for that route, keeping
  "never post it publicly"); `CHANGELOG.md` 0.21.0; version bump; you publish it with **Actions →
  Release → Run workflow**.
  *Verify:* CI and the Release run pass; Releases shows 0.21.0.
  *Done (code):* `docs/beta/owner.md`, `docs/beta/log.md`, friend guide, CHANGELOG 0.21.0,
  version 0.21.0, owner's test `docs/testing/08-friend-beta.md` (task 7) written.
- [ ] 7. **Your test (`docs/testing/08-friend-beta.md`):** your installed 0.20.0 announces 0.21.0
  (the first real update notice) and updates in place; make an invite code; act as a friend in
  Windows Sandbox (or a second Windows user account): install, use the code, connect your own Page
  (you're an admin, so it works like a tester), post one test item, save a problem report and check
  it holds no secrets; then the tester invite flow with one real friend.
  *Verify:* you run 08 and it passes.
- [ ] 8. **The beta (two weeks):** each friend follows the friend guide with their code; day 1, 3,
  7 and 14 check-ins from `docs/beta/owner.md`; every problem goes into `docs/beta/log.md` (who,
  what, report file, fix, version) and is fixed as its own small task with a release; the friend
  guide is updated with whatever confused people.
  *Verify:* 2–3 friends ran it for 14 days, every logged problem is fixed or written up as a known
  limit, guide updated; ROADMAP Phase 4 ticked.

## Risks and open questions
- **Posts are hidden in development mode (confirmed, fixed).** Meta shows data made by a
  development-mode app only to people with a role on the app. Switching the app to Live (no App
  Review; needs a privacy policy URL) made the posts public and the connection kept working. Not yet
  tried: getting a *new* token from Graph API Explorer while the app is Live (task 7 does it).
- **The secret leaves your PC.** Anyone holding it can act as your app (not as you or your Pages).
  Send codes only privately, delete the messages, and keep testers to people you trust. Resetting
  the secret after the beta may disconnect everyone using your app: check what Meta says before
  doing it (open question, answered in `docs/beta/owner.md`).
- **Meta's tester terms:** testers are meant to be people testing your app on your behalf. That
  fits a two-week beta; long-term use by friends belongs to the paid "Log in with Facebook" route
  (Phase 5).
- **Graph API Explorer for testers:** a friend may have to register as a Meta developer (free,
  needs a phone number) before Explorer lets them pick your app. Unconfirmed until the first friend
  tries; the wizard text covers both cases.
- **Up to 50 testers** on an app not linked to a business portfolio: no limit for this beta.
- **Windows coverage:** only one of Windows 10/11 is covered by your PC; one friend should have the
  other.

# Phase 3: Windows installer and updates (complete, 2026-12-10)

**Goal:** friends install the app with a double-click on Windows 10/11, it starts with Windows,
tells them when a new version is out, and uninstalls cleanly.

**How it fits together:** PyInstaller freezes the app into one folder (`ITPostsForYou.exe` plus
Python, Qt, Pillow and ffmpeg); Inno Setup wraps that folder into `ITPostsForYou-Setup-<version>.exe`.
Both are built on GitHub's Windows runners, which also install the result silently, start it in a
self-test mode, and uninstall it, so every push proves the installer works. A tag `v<version>`
publishes the Setup.exe as a GitHub Release, which the app's update checker reads. Installing is
per user (no admin rights, no UAC prompt). Data stays in `%LOCALAPPDATA%\ITPostsForYou`, so the
pip-installed copy and the installed app share the same Pages, queues and schedule.

## Tasks
- [x] 1. **Frozen app:** `packaging/itposts.spec` (PyInstaller, one folder, windowed, icon,
  version info; ffmpeg from imageio-ffmpeg, keyring's Windows backend, pillow-heif; unused Qt
  modules left out), `packaging/build.ps1`; a hidden `--self-test` option that loads every part
  (database, Qt window offscreen, ffmpeg runs, Credential Manager reachable) and exits 0/1;
  a Windows mutex so the installer can tell the app is running. CI job `build` on windows-latest.
  *Done (code):* passes on GitHub's Windows (all 7 self-test checks, Credential Manager included);
  app folder 227 MB. HEIC now via pi-heif (read-only, LGPL) instead of pillow-heif (GPL wheels).
- [x] 2. **Third-party notices:** `packaging/notices.py` writes `THIRD-PARTY-NOTICES.txt` from the
  bundled packages' own licence files (Python, Qt/PySide6 LGPL, Pillow, pillow-heif/libheif,
  keyring, imageio-ffmpeg) plus ffmpeg's GPL notice and where to get its source; shipped in the
  app folder; Settings → About → "Licences" opens it.
  *Done (code):* `itposts/notices.py` (`python -m itposts.notices <file>`); GPL/LGPL texts in
  `itposts/licenses/`; the build log lists the bundled packages.
- [x] 3. **Installer:** `packaging/installer.iss` (Inno Setup): per-user install to
  `%LOCALAPPDATA%\Programs\IT Posts For You`, Start-menu shortcut, optional desktop shortcut,
  "Start with Windows" ticked by default (the same Run entry the app's setting uses), launch at
  the end; closes a running app before upgrading or uninstalling; the uninstaller removes the
  shortcuts and the Run entry and asks whether to delete your content, settings and saved
  Facebook connection too (default: keep). App support: `--forget-secrets`.
  *Verify:* CI installs silently, runs the installed self-test, checks the Run entry, upgrades over
  itself, uninstalls silently and checks the folder and Run entry are gone.
  *Done (code):* `packaging/installer.iss`, `build.ps1`, `test-installer.ps1`, `build.yml`: all
  checks pass on GitHub's Windows; Setup.exe 63 MB. The app's `--start-with-windows on|off` keeps
  the installer's choice and the app's setting in step (an update keeps the user's choice).
- [x] 4. **Licence and feature switches:** `itposts/license.py`: edition "Free", every feature
  switched on, one place to ask `enabled("feature")`; Settings → About shows the edition.
  *Verify:* unit tests; nothing behaves differently.
  *Done (code):* `itposts/license.py`; Settings → About shows the edition.
- [x] 5. **Update checker:** `itposts/updates.py` reads the latest GitHub Release (at most once a
  day, in the background, never sends anything about you), compares versions; Home shows "Version X
  is available" with a Download button, plus one tray pop-up per new version; Settings: "Check
  for updates" on/off and "Check now".
  *Verify:* tests with a fake server (newer, same, older, offline, garbage); no network in tests.
  *Done (code):* `itposts/updates.py`, `app/updater.py`; only GitHub links are ever opened; the
  answer is kept in the database so a restart doesn't ask again.
- [x] 6. **Releases:** `.github/workflows/release.yml`: on a `v*` tag, build, run the installer
  test, publish the GitHub Release with the Setup.exe and the notices; version taken from the code
  and checked against the tag.
  *Verify:* the first release (v0.20.0) appears on GitHub with the Setup.exe; the update checker
  of an older build sees it.
  *Done (code):* `release.yml` (tag must match the code and have a `CHANGELOG.md` section).
- [x] 7. **Friend guide + your test:** `docs/friend-guide.md` (one page: download, SmartScreen
  "More info → Run anyway", install, the wizard, first queue and posting time, where help is);
  `docs/testing/07-installer.md` for you: install on your PC (and on a fresh Windows 10/11, e.g.
  Windows Sandbox or another PC), sign out/in, update, uninstall.
  *Verify:* you run 07 and it passes; ROADMAP Phase 3 ticked.
  *Done (code):* both guides written; README points to the download.

## Risks and open questions
- **Unsigned installer:** SmartScreen warns ("Windows protected your PC"); the friend guide shows
  the two clicks. Some antivirus programs distrust new unsigned PyInstaller apps; if a friend's
  does, we note it and consider signing early.
- **Size:** Qt + ffmpeg make the download roughly 80–120 MB. Acceptable; trimmed where safe.
- **A fresh Windows 10/11 PC:** CI's runner is Windows Server, close but not the same. Your test on
  Windows Sandbox (Windows Pro) or a friend's PC covers the rest.
- **The pip copy and the installed app:** they share data and the single-instance lock, and the
  "Start with Windows" entry points to whichever was started last. After installing, use the
  installed app; `pip uninstall` the old copy when happy.
- **Releases are public:** the repository is public, so the Setup.exe on its Releases page can be
  downloaded by anyone with the link. It contains no secrets (each person uses their own Facebook app).

# Phase 2: Desktop app (complete, 2026-12-10)

**Goal:** a Windows program where a non-technical person sets up, fills queues, schedules and
watches posting entirely with windows and drop-downs, while posting runs quietly from the tray.

**How it fits together:** the window (`src/itposts/app/`, PySide6) sits on top of the Phase 1
engine unchanged. The scheduler runs in a background thread with its own database connection;
its events arrive in the window as Qt signals and as tray notifications. Anything slow
(Facebook calls, media fixing, previews) runs in a worker thread, so the window never freezes.
The same run lock as `itposts run` means the app and the command line can never post at once.
Screens are tested headless with pytest-qt (`QT_QPA_PLATFORM=offscreen`) on Windows and Linux;
how they look is checked by you with screenshots.

## Tasks
- [x] 1. **App shell:** add PySide6 + pytest-qt; `src/itposts/app/` with `main.py` (entry
  `py -m itposts.app`, later the .exe), a main window with a sidebar (Home, Library, Schedule,
  Upcoming, Activity, Pages, Settings) holding placeholder screens, app icon, window size
  remembered; one instance only (a second start brings the open window to the front);
  SQLite switched to WAL mode with a busy timeout so two threads can share the database.
  *Verify:* offscreen tests open every screen; CI green; you start it and send a screenshot.
  *Done (code, v0.8.0):* `itposts.app` package (window, screens, single.py, icon); owner's test on Windows passed (window shown).
- [x] 2. **Background posting + tray:** the scheduler in a worker thread (ticks every 30 s,
  holds the run lock), events → Qt signals; tray icon with Open / Pause posting / Quit; closing
  the window keeps posting in the tray; tray notifications replace the PowerShell pop-up; Home
  screen shows "Posting is on/paused", the next 5 posts (planner) and unseen alerts.
  *Verify:* tests with a fake clock and fake Facebook (a due post is published from the thread,
  pause stops it, quit releases the lock); you leave it in the tray and a test slot posts.
  *Done (code, v0.9.0):* `app/engine.py` (worker thread, pause kept in the DB, resume skips the
  paused times, waits while `itposts run` holds the lock), `app/tray.py`, Home screen; owner's test passed.
- [x] 3. **Pages screen:** list of connected Pages with health (OK / problem + reason, checked
  in a worker), switch a Page on/off, "Check again", "Reconnect", remove a Page (keeps history).
  *Verify:* tests with FakeGraph for OK, expired and wrong-app tokens; you see your Page as OK.
  *Done (code, v0.10.0):* `app/pages.py`, `app/health.py` (results kept in the DB), `app/background.py`
  (thread-pool helper), `app/context.py`; DB `remove_page` / `page_only_uses`. Reconnect / Add Pages
  explain `itposts connect` until the wizard (task 4). Owner's test passed (real Page shows Working).
- [x] 4. **Setup wizard:** opens on first start (and from Pages → Add Pages): welcome →
  create your Facebook app (the steps you did, with links and short notes; text kept in one file
  so it is easy to update when Meta changes its site) → App ID + App Secret (hidden field, paste
  works) → token from Graph API Explorer → tick Pages → health check → done. Uses Phase 1
  `connect()`; secrets go straight to Credential Manager.
  *Verify:* wizard tests with FakeGraph (happy path, wrong secret, no Pages); you reconnect your
  Page through it.
  *Done (code, v0.11.0):* `app/wizard.py` (QWizard; Facebook calls in the background; fields
  hidden; saved secret reused on reconnect), `app/wizard_text.py` (all Meta steps); opens on first
  start and from Add Pages / Reconnect; `connect.finish_connect`. Owner reconnected their real Page with it.
- [x] 5. **Content library:** queues on the left (add / rename / delete, items waiting per type);
  items on the right with thumbnails (photos via Pillow, videos via an ffmpeg frame; cached);
  add with a button or by dragging files in (copied into the library), add text / quote dialog,
  edit title + description, reorder (up / down and drag), delete; used items shown greyed under
  "Already posted". DB additions: rename/delete queue, update/move item.
  *Verify:* tests for each action and the DB additions; you add your own photos and videos.
  *Done (code, v0.12.0):* `app/library_screen.py`, `library.py` (copy in / tidy up), `thumbs.py`
  (cached; video frame with a play sign); DB rename/delete queue, update/move/reorder item,
  counts, used items, item_busy. Owner's test passed (drag-in, thumbnails, title, text). v0.12.1:
  square thumbnail tiles so the text lines up; the status message clears when you change queue.
- [x] 6. **Preview:** pick an item and a post type → shows what will actually be posted (fixed
  photo, 9:16 version, quote card, Story with title/description; a frame for videos) plus the
  list of changes, made in a worker.
  *Verify:* tests that previews come out at the right sizes; you check a few by eye.
  *Done (code, v0.13.0):* `preview.py` (photos and quote cards go through the same `prepare` as
  posting; videos give one frame shaped like the fixed video, via `media.video_still`, no full
  encode), `app/preview_dialog.py` (made in the background; only the latest choice is shown; its
  files are removed on close), "Preview…" button in the Library (starts on the type the queue's
  weekly slots post). Owner's test passed.
- [x] 7. **Schedule screen:** weekly slots table; add/edit dialog with weekday checkboxes
  (+ "every day"), time drop-downs (hour, minutes in 5-minute steps), post type, queue, Pages
  checklist, name; on/off; delete; warns when the queue has nothing that post type can use.
  One-off posts: date + time picker, content picker (from a queue or new), Pages. DB addition:
  update slot.
  *Verify:* tests for add/edit/delete and validation; you set up your real schedule.
  *Done (code, v0.14.0):* `app/schedule.py` (weekly times table with On tick boxes, add/edit
  dialog, empty-queue warning before saving; one-off posts from a queue or new text/quote/file,
  edit and cancel until posting starts). DB: update_slot, get_slot, update/cancel/get fixed post;
  items planned for a one-off post are no longer taken by weekly times. Owner's test passed.
- [x] 8. **Upcoming:** the next 14 days from the planner, grouped by day, with "Skip this one",
  "Post now" and "Edit slot"; below it, recent posts with links to Facebook and failures with
  the reason. Scheduler additions: skip an occurrence, post an occurrence now.
  *Verify:* tests that skip and post-now affect only that occurrence and never post twice;
  you skip one and post one early.
  *Done (code, v0.15.0):* `app/upcoming.py` (14 days by day; being posted / retrying shown first;
  Skip this one + Undo skip, Post now, Edit…, Preview…; Recently: posted with an "open on Facebook"
  link, failures with the reason, skips with why). `scheduler.py`: skip_occurrence, undo_skip,
  post_now (claims that occurrence with the item shown, in one locked transaction, so it can't
  post twice); the engine checks at once after Post now. Owner's test passed.
- [x] 9. **Activity + Settings:** Activity: the event log (filter "needs me"), unread badge on
  the sidebar, mark all seen, open the log folder. Settings: branding with a live quote-card
  preview, open the backgrounds folder, start with Windows (HKCU Run entry), notify on every
  post on/off, about + version.
  *Verify:* tests (the registry entry only on the Windows CI runner); you toggle them.
  *Done (code, v0.16.0):* `app/activity.py` (filters Everything / Needs me / Posts / Problems,
  new attention items in bold and counted on the sidebar, Mark all as seen, Open log folder),
  `app/settings_screen.py` (branding saved as you type with a live card preview drawn in the
  background, backgrounds folder, start with Windows, pop-up for every post, about + data folder),
  `startup.py` (HKCU Run entry, kept up to date at each start; `--background` starts in the tray).
  Owner's test passed.
- [x] 10. **Polish and walkthrough:** plain-language error dialogs, empty-state hints on every
  screen ("No queues yet: add one"), a crash handler that logs and shows a friendly message,
  keyboard shortcuts, sensible tab order; a full walkthrough guide
  (`docs/testing/06-desktop-app.md`) that you run start to finish.
  *Verify:* your walkthrough passes; ROADMAP Phase 2 ticked.
  *Done (code, v0.17.0):* `app/errors.py` (every problem in plain words, secrets blanked; a crash
  catcher that writes the full details to the log, plus hard crashes to `logs/crash.log`, and shows
  a short message with "Open log folder"; a failed start says so instead of vanishing),
  `app/keys.py` (one list of shortcuts, shown with F1 and in Settings: Ctrl+1–7 screens, F5, Ctrl+W,
  Ctrl+Q with a question first, and per-screen keys such as Ctrl+N, Enter, Space, Delete, Ctrl+Z;
  Delete only acts in the list that has the keyboard), hints inside every empty list and table,
  Home names the next setup step, Tab goes from each list to its buttons. Walkthrough:
  `docs/testing/06-desktop-app.md`. Owner's test passed (walkthrough run start to finish).

## Risks and open questions
- **Two threads, one database:** the window and the scheduler use separate SQLite connections in
  WAL mode with a busy timeout; covered by a test that writes from both at once.
- **Tray notifications before packaging** show "Python" as the sender; Phase 3's installer gives
  them the app's own name and icon.
- **Headless tests can't judge looks:** layout and readability are checked by your screenshots
  at the end of each task.
- **Meta changes its developer site:** the wizard's step text lives in one file; when it drifts,
  only that file changes.
- **PySide6 is large** (about 200 MB installed, roughly 80 MB in the installer). Fine for now;
  Phase 3 trims unused Qt modules.
- **The command line stays:** `itposts run` and the other commands keep working; the run lock stops
  the app and `itposts run` from posting at the same time.

# Phase 1: Posting engine (complete, 2026-12-09)

**Goal:** a tested, command-line posting engine for Facebook Pages that the desktop app
(Phase 2) will sit on top of.

## Tasks
- [x] 1. **Project skeleton:** `src/itposts/` package, `pyproject.toml`, pytest, ruff,
  `.gitignore`, GitHub Actions running tests on Windows + Linux.
  *Verify:* CI is green on an empty test.
  *Note:* lint + 4 tests pass locally and in GitHub Actions on Windows and Linux (Python 3.12).
- [x] 2. **Data model:** SQLite tables for pages, content items, queues, recurring slots,
  fixed posts and post history, plus a schema-version table for upgrades.
  *Verify:* unit tests create, read and upgrade the database.
  *Note:* `src/itposts/db.py`. The schema version uses SQLite's built-in `user_version` instead of a
  separate table. Queues hold mixed content; a slot takes the next item its post type can use
  (quote cards count as photos). The database itself refuses a second 'posted' row for the same
  occurrence and page. 21 new tests.
- [x] 3. **Secure settings:** page tokens in Windows Credential Manager via `keyring`;
  app folder under `%LOCALAPPDATA%\ITPostsForYou`.
  *Verify:* tests with a fake keyring; a token never appears in the database or logs.
  *Note:* `paths.py` (app folder + settings.json), `vault.py` (Credential Manager; the app secret
  is stored there too), `log.py` (rotating UTF-8 log that hides tokens, secrets and `access_token=`
  values). Includes a test against the real Credential Manager that runs on the Windows CI machine.
- [x] 4. **Facebook connection:** user token → long-lived token → list Pages → Page tokens
  (from the current `get_token.py`), plus a health check (token valid, permissions present).
  *Verify:* tests against recorded API responses; one manual run on a real Page.
  *Note:* `facebook/graph.py` (client, Graph API v26.0 → v27.0 in task 5, errors explained in plain language),
  `facebook/connect.py` (connect + health check), `itposts connect / pages / check` commands.
  Real-Page test passed on Windows (2026-12-09): `itposts check` → OK, no warnings
  (Page token valid, never expires, correct Page and app, all permissions, live call works).
  Found and fixed during the test: Ctrl+V doesn't paste into hidden prompts in the classic
  PowerShell console → secrets are now read from the clipboard on Enter (v0.1.1).
- [x] 5. **Publishers:** photo, text, feed video (resumable upload), Reel, photo Story and
  video Story, with the optional title + description (post text for feed photos, title and
  description fields for feed videos), behind a `Platform` interface so Instagram can be added later. Check the
  current Graph API version and the size and length limits for each type against Meta's docs first.
  *Verify:* tests with a mocked API; `itposts post-now --type X --page Y` posts each type to a real test Page.
  *Note:* `platform.py` (Publisher interface), `facebook/publish.py`, `itposts post-now`. Built from
  Meta's v27.0 docs (read 2026-12-09); Graph API moved to **v27.0** (latest, 2026-11-04). Feed videos use
  the chunked `start/transfer/finish` upload on graph-video (works with Page tokens); Reels and video
  Stories use rupload; Reels/video Stories are polled until processed so rejections show as failures.
  Limits found: Reels 3–90 s and Story videos 3–60 s, 9:16, ≥540×960, 24–60 fps; photos ≤10 MB;
  **30 API Reels per Page per 24 h** (the scheduler must respect this; task 8). 25 new tests.
  **Real test passed (2026-12-09):** the owner published all six types to their Page from Windows
  (photo with title + description, text, feed video, Reel, photo Story, video Story).
- [x] 6. **Media fixer:** Pillow + bundled ffmpeg. Converts formats, resizes, crops or pads to
  the right shape per type (9:16 Reels/Stories), trims videos that are too long and
  logs every change.
  *Verify:* test files of every bad shape and format come out valid.
  *Note:* `media.py`; ffmpeg comes from `imageio-ffmpeg` (a pip wheel with the binary for Windows, so
  PyInstaller can bundle it; no ffprobe, so videos are read from `ffmpeg -i`); HEIC via `pillow-heif`.
  Photos: HEIC/WEBP/BMP/TIFF → JPEG, camera rotation applied, >10 MB shrunk, Stories 1080×1920.
  Videos: H.264 yuv420p + AAC; Reels/Stories 1080×1920, 3–90 s / 3–60 s (cut or hold the last frame),
  24–60 fps, AAC 48 kHz stereo (silent track added if none); feed videos keep their shape.
  Shapes: ratio 0.50–0.65 is cropped to 9:16, anything else goes on a blurred copy of itself.
  Already-valid files are used as they are (no re-encode). The fixed file is re-read and checked.
  `post-now` fixes first (`--no-fix` to skip); new `itposts fix --type X --file Y` saves
  `Y-X-fixed.*` next to the original. 40 new tests, including real ffmpeg encodes. v0.3.0.
  **Real test passed (2026-12-09):** on Windows, a landscape video was fixed to a 1080x1920 Reel and
  published; an upright Reel was correctly left alone. Found: Windows PowerShell's Get-Content shows
  "×" in the UTF-8 log as "Ã—" → messages now use a plain "x"; docs read the log with -Encoding UTF8.
- [x] 7. **Quote cards and text overlays:** port `render.py` (Windows fonts, matching
  backgrounds for feed and Story), and add a title + description overlay for photo Stories
  (readable on light and dark photos, auto-fit for long text).
  *Verify:* renders feed and Story images and overlays; tests check sizes and that long text fits.
  *Note:* `cards.py` (quote cards: feed 1080x1350, Story 1080x1920; same quote → same background via
  a seed from the text; optional background photos in `%LOCALAPPDATA%\ITPostsForYou\backgrounds`;
  brand monogram/name/watermark in settings.json; legacy look kept, about 5x faster).
  Story text: title + description on a dark fade in the lower part, clear of Facebook's top bar
  and reply box; shrinks to fit, then cuts with "…" (title ≤3 lines, description ≤7). Videos get
  the same text via an ffmpeg overlay. `prepare.py` runs quote card → fixer → Story text, so the
  scheduler gets a ready PostRequest. CLI: `post-now --quote`, `fix --title/--description`,
  `itposts quote`, `itposts brand`. 26 new tests. v0.4.0.
  **Real test passed (2026-12-09):** branding, quote cards, Story text preview, and posting a feed
  quote card, a quote Story and a video Story with text all worked on the owner's Page.
- [x] 8. **Scheduler:** turns recurring slots and fixed posts into due jobs; catches up once
  after downtime; double-post protection through post history; empty queue → skip + event.
  *Verify:* tests with a fake clock covering a week, a restart, a sleep gap and an empty queue.
  *Done (2026-12-09):* `scheduler.py` (`Scheduler.tick()`), `events.py`, DB schema v2 (`jobs`,
  `job_pages`, `state`; v1 databases upgrade in place). Claiming an occurrence picks its item once,
  so all Pages get the same item even across a restart. Catch-up: only the latest missed time per
  slot, and only if ≤12 h late; older ones are reported as missed. One-off posts too. Retries after
  5/15/60/180 min, then give up; a broken connection asks to reconnect; ≤30 Reels per Page per
  24 h (extra ones wait). Empty queue → skip + "add more"; ≤3 left → warning. All Pages off → skip
  and keep the item. 27 new tests (fake clock: a week, restart, crash halfway, sleep gap, too late,
  clock going back, empty queue, retries, reconnect, Reel limit). v0.5.0.
  Known limit: a crash in the instant between Facebook accepting a post and the app recording it
  can repeat that one post; Facebook's API has no way to make a publish call idempotent.
- [x] 9. **Events and log:** one event stream (posted, failed, queue empty, token problem)
  written to the log, for Phase 2 to show as notifications.
  *Verify:* tests; the log is readable.
  *Done (2026-12-09):* `events.py` `EventStream.emit()` saves each event in the DB (schema v3 `events`
  table, kept 90 days, seen/unseen for an unread badge), writes it to logs/itposts.log (warnings for
  things that need the user), calls subscribed listeners (the Phase 2 window), and calls the notifier
  for failed / queue empty / queue low / missed / reconnect / Reel limit. Repeats about the same
  queue or Page are notified at most once per 12 h (still saved). Messages pass the secret
  redaction. A broken listener never stops posting. `post-now` writes to it too; new `itposts log
  [--attention]`. 12 new tests. v0.6.0. The Windows pop-up itself is plugged in by task 10 / Phase 2.
- [x] 10. **CLI and dry-run:** `itposts run` (scheduler loop), `itposts dry-run --days 7`
  (prints what would post), `itposts post-now`.
  *Verify:* a 7-day dry-run on sample data matches the schedule by hand.
  *Note:* `itposts run` (`cli_plan.py`): ticks every 30 s, prints events, Windows notifications
  (`notify.py`: Windows' own toast via PowerShell, text passed in environment variables, XML-escaped),
  prunes the log daily, and a single-instance lock (`runlock.py`) so two copies can never post.
  `itposts dry-run --days N` (`planner.py`): read-only look-ahead that hands out queue items exactly
  like the scheduler (test: a hand-worked week matches, and the real scheduler then posts exactly
  that). Content/schedule commands until the GUI: `queue add/list/show`, `add` (files are copied into
  the app's library), `slot add/list/remove`, `schedule`. 15 new tests. v0.7.0.
  **Real test passed (2026-12-09):** on the owner's PC a slot and a one-off post published by
  themselves under `itposts run`; the Windows notification showed; a second copy refused to start.

## Risks and open questions
- Facebook's current limits for Reels and Stories (lengths, sizes) and the API version need checking first.
- Trimming long videos changes the content. It's automatic per your instruction, but each trim is logged.
- Building and testing the Windows installer needs GitHub Actions; the GUI must be tried by you on a real Windows PC.
- Real posting tests need a test Facebook Page; any Page you control is fine.
