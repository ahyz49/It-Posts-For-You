# Roadmap: IT Posts For You

## Phase 1: Posting engine (no interface yet) ✅ done 2026-12-09
Goal: everything that posts and schedules works and is tested, driven from a command line.
Done when:
- [x] Every post type (photo, text, feed video, Reel, photo Story, video Story) publishes to a real test Page
- [x] Media fixer turns off-spec photos and videos into valid ones for each type
- [x] Recurring slots and fixed posts produce the right posts at the right times, with no doubles after a restart or catch-up
- [x] Empty queue → slot skipped and a notification event recorded
- [x] Quote-card generator works as a content source
- [x] Optional title + description: post text for feed photos and videos, drawn on the image for photo Stories
- [x] Automated tests pass

## Phase 2: Desktop app
Goal: a non-technical person can do everything from windows and drop-downs.
Done when:
- [x] Setup wizard: create the Facebook app (guided), connect Pages, health check
- [x] Content library: add files and text, organise queues, preview fixed media
- [x] Schedule screen: weekday and time drop-downs, target Pages, post type, queue
- [x] Calendar/queue view: upcoming posts, with edit, skip and post-now
- [x] Activity log, Windows notifications, system tray, start with Windows

## Phase 3: Windows installer and updates
Goal: friends can install it with a double-click.
Done when:
- [x] GitHub Actions builds Setup.exe (bundling Python, Qt and ffmpeg)
- [x] Installs, starts with Windows and uninstalls cleanly on a fresh Windows 10 and 11 PC
  (owner's PC + GitHub's Windows runner; the other Windows version gets checked in the friend beta)
- [x] Update checker announces new versions
- [x] License/feature-switch module in place (everything unlocked in the free version)
- [x] One-page friend setup guide
- [x] Third-party notices shipped with the installer (ffmpeg from imageio-ffmpeg is GPL: include its
  license and where to get its source; Pillow, pi-heif/libheif, Qt, keyring)

## Phase 4: Friend beta
Goal: proven on other people's PCs and Pages.
Done when:
- [ ] 2–3 friends install and run it for two weeks
- [ ] Their problems fixed; guide updated

## Phase 5: Later / paid (not scheduled)
- Upload Facebook posts ahead of time as scheduled posts, so they go out with the PC off
- Instagram (once accounts are Business/Creator)
- "Log in with Facebook" server, App Review, code signing, licensing
- Cloud runner and mobile companion app; macOS build
