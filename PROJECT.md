# IT Posts For You

## Goal
A standalone Windows desktop app that publishes photos, text posts, feed videos, Reels and
Stories to one or more Facebook Pages on a schedule the user sets with drop-down menus.
It is built once by us and handed to friends, who install it with a double-click and set it
up themselves. No Claude or other AI is needed to run it.

## Users
- The owner (first user and tester).
- Friends who manage their own Facebook Pages. They are not technical: they need an
  installer, a setup wizard and plain-language messages.

## Must-haves (v1)
- **Several Facebook Pages** in one setup, each connected and health-checked.
- **Post types:** photo, text-only post, feed video, Reel (9:16), Story (photo or video).
  Media posts go out **with no caption** by default. For text posts the text is the content.
- **Optional title + short description** on photos (and feed videos):
  - feed post: shown as the post text above the photo (title on the first line, description below);
    for feed videos, Facebook's own title and description fields are used;
  - Story: Facebook Stories have no text field, so the title and description are drawn
    onto the 9:16 image as a styled text overlay (same look as the quote cards).
  Leave both empty and the post goes out with no text, as before.
- **Quote cards:** keep the existing quote-image generator (monogram, quote, watermark,
  generated backgrounds) as a content source.
- **Content library and queues:** the user provides all photos and videos; they are grouped
  into queues (for example "Reels", "Morning photos").
- **Schedule, two ways, usable together:**
  - recurring slots: weekday(s) + time from drop-downs → takes the next item from a queue;
  - fixed posts: a specific item on a specific date and time (calendar).
- **Cross-posting:** one slot or post can target several Pages at once.
- **Empty queue:** skip that slot and notify the user to add more content.
- **Automatic media fixing:** convert, resize, crop or pad photos and videos to what
  Facebook accepts for each post type (for example 9:16 for Reels and Stories).
- **Notifications:** an in-app activity log plus Windows pop-up notifications for posts,
  failures, empty queues and connection problems.
- **Runs in the background:** system-tray app, starts with Windows, catches up once on
  posts missed while the PC was off or asleep, never double-posts.
- **Double-click installer** for Windows, plus a first-run setup wizard.
- **Room for later:** update checker, a license module that does nothing yet, feature
  switches, and platforms as separate modules.

## Out of scope (v1)
- Personal profiles (no official API; automating them risks bans).
- Instagram: the target accounts are not Business/Creator. The platform modules leave room for it.
- Captions on media posts, AI-generated content.
- Mobile apps and cloud hosting: planned for a later or paid stage.
- macOS.

## Tech stack
- Python 3.12, PySide6 (Qt) for the desktop interface and system tray.
- SQLite for accounts, content, queues, schedule and history.
- Pillow for quote cards and photo fixing; a bundled ffmpeg for video fixing.
- Facebook Graph API over HTTPS (photos, feed, videos, Reels, Stories).
- Page tokens stored in Windows Credential Manager (`keyring`), never in plain files.
- PyInstaller + Inno Setup for the installer, built on GitHub Actions Windows runners.

## Decisions
- 2026-12-09: Facebook Pages only; Instagram deferred.
- 2026-12-09: Each user creates their own Facebook developer app, guided by an in-app
  wizard. Free, no App Review, keys stay on their PC. A "Log in with Facebook" server
  is reserved for the paid version.
- 2026-12-09: Media posts carry no caption by default; an optional title + short
  description can be added per photo/video (post text in the feed, drawn on the image for Stories).
- 2026-12-09: Empty queue → skip and notify, don't loop.
- 2026-12-09: Media that doesn't fit is fixed automatically.
- 2026-12-09: Mobile deferred to a later cloud/paid stage.
- 2026-12-09: Windows 10/11 only; interface in English.
- 2026-12-10: For the friend beta, friends use the owner's Facebook app as Testers instead of
  making their own; the owner gives each one a private invite code (App ID + secret). Their own-app
  route stays in the wizard.
- 2026-12-09: Installer is unsigned during free testing. Friends see a SmartScreen
  warning (More info → Run anyway). Code signing comes with the paid version.
