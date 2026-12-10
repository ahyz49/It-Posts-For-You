# Test: invite codes, problem reports and your first real update (Phase 4)

About 30 minutes. Tick each box as you go. If a step goes wrong, stop and send its number with a
screenshot.

> Before any screenshot: close or cover any Facebook or Graph API Explorer tab, and never show an
> invite code (it holds your App Secret).

## 0. Publish 0.21.0 (once)

- [ ] 0.1 GitHub → **Actions** → **Release** → **Run workflow** (branch main). Wait for the green
  tick (about 15 minutes).

## 1. The update notice (your first real one)

- [ ] 1.1 In your installed app (0.20.0), **Settings → Check now**. It says version 0.21.0 is
  available. (Left alone, the app also finds it by itself within a few hours.)
- [ ] 1.2 **Home** shows a card *Version 0.21.0 is available* with **Download**, and the tray showed
  a pop-up about it.
- [ ] 1.3 Click **Download**: the Releases page opens. Download `ITPostsForYou-Setup-0.21.0.exe` and
  run it (**More info → Run anyway** if Windows warns). It closes the app, updates it and opens it
  again with your Pages, queues and schedule. The bar at the bottom says `0.21.0`.

## 2. Invite a friend (the owner's side)

- [ ] 2.1 **Settings** scrolls if the window is small; the **Friends** box says you can invite friends
  and **Invite a friend** is clickable.
- [ ] 2.2 Click it. The window explains what the code gives away and the 3 steps. The code is dots
  until you click **Show**. Change your name in the box: the code changes.
- [ ] 2.3 Click **Copy**, paste it into Notepad: one line starting `ITPOSTS-INVITE-1:`. Wait 2 minutes,
  then press Ctrl+V in Notepad again: nothing (the clipboard was cleared). Close Notepad without
  saving.

## 3. Be your own friend (a second Windows account)

This checks the friend's whole route on a clean setup. You use your own Page (you're its app's
admin, so it works like a Tester).

- [ ] 3.1 Make a temporary Windows user: **Settings → Accounts → Family & other users → Add someone
  else to this PC → I don't have this person's sign-in information → Add a user without a Microsoft
  account**, name `beta-test`, any password. (If your Windows is Pro, Windows Sandbox works too.)
- [ ] 3.2 In your own account, copy a fresh invite code into a text file in `C:\Users\Public\` (it's
  deleted in 3.9). Sign out, sign in as `beta-test`.
- [ ] 3.3 Download the Setup from the Releases page and install it. The app opens with the setup
  window.
- [ ] 3.4 Choose **I have an invite code from a friend**, paste the code. It says *Code accepted:
  you'll post through \<your name\>'s Facebook app*. Try pasting only half of it first: it says the
  code is incomplete.
- [ ] 3.5 **Next** goes straight to the token step, which says to choose *\<your name\>'s app* in
  Graph API Explorer. Log in to Facebook in the browser, get the token as usual, paste it,
  **Next**, tick your Page, **Next**. It says your Page is ✔ working.
- [ ] 3.6 **Settings → Friends** says you're using \<your name\>'s Facebook app and **Invite a
  friend** is greyed out.
- [ ] 3.7 **Settings → Save a problem report**: a message names the zip on the Desktop and the
  folder opens. Open the zip: `summary.txt` shows the version, Windows 10, your Page, and
  `logs/`. Search it (Ctrl+F) for `EAA` and for the first 6 letters of your App Secret: neither is
  there.
- [ ] 3.8 Uninstall the app in this account, choosing **Yes** to delete its data. Sign out.
- [ ] 3.9 Back in your own account: delete the text file from 3.2, and remove the `beta-test` user
  (Settings → Accounts → Family & other users → Remove). Your app still shows your Page as working.

## 4. One real friend

- [ ] 4.1 Follow `docs/beta/owner.md` → *Adding a friend* with your first friend.
- [ ] 4.2 They're connected, their Pages screen shows ✔ working, and you've both deleted the
  message with the code. Add them to `docs/beta/log.md` (or tell me their Windows version and
  I'll add them).

## Report back

Say **"Beta test passed"** if every box is ticked, or send the step numbers that went wrong.
