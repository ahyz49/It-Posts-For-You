# Walkthrough: the desktop app from start to finish (Phase 2, task 10)

This walkthrough goes through every screen of the app, the way a friend would use it. Run it from
top to bottom and tick each box as you go. It takes about 30 minutes. One step posts a short test
text to your Page; you can delete that post on Facebook afterwards.

If any step doesn't do what it says, stop there. Note the step number and send a screenshot.

> **Before any screenshot:** close or cover any Facebook or Graph API Explorer tab. Never send
> your App Secret or a token, not even part of one.

## 1. Update and start

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

If the app is already running, right-click its tray icon (bottom right, near the clock) →
**Quit (stops posting)**. Then start it:

```powershell
py -m itposts.app
```

- [ ] 1.1 The window opens on the screen you used last. The bar at the bottom says
  `IT Posts For You 0.17.0` (or newer) and "Posting is on".
- [ ] 1.2 Run `py -m itposts.app` again in a second PowerShell window. No second window opens:
  the open one comes to the front.

## 2. Keyboard: moving around

- [ ] 2.1 Press **F1**. A list of keyboard shortcuts opens. Close it with **Esc**.
- [ ] 2.2 Press **Ctrl+1**, **Ctrl+2** and so on up to **Ctrl+7**. Each one opens the next screen
  in the sidebar (Home, Library, Schedule, Upcoming, Activity, Pages, Settings).
- [ ] 2.3 On the Library (**Ctrl+2**), press **Tab** a few times. The highlight goes down the
  queue list and its buttons, then into the items list and its buttons, and then to the
  "Add…" buttons. It never jumps around the screen at random.

## 3. Home

- [ ] 3.1 **Ctrl+1**. The status card says "Posting is on". "Coming up" lists your next posts.
  "Needs you" shows problems, or "Nothing needs you right now."
- [ ] 3.2 Press **Ctrl+P**. The card turns yellow: "Posting is paused". Press **Ctrl+P** again:
  it's back on (green).

## 4. Pages

- [ ] 4.1 **Ctrl+6**. Your Page "Ahmad Hussain" shows **Working** with a green edge.
- [ ] 4.2 Click **Check again**. It says "Checking with Facebook…", then "Last checked …".
- [ ] 4.3 Press **Ctrl+N** (or click **Add Pages**). The setup wizard opens. Click **Cancel**:
  nothing changes. (You already connected your Page with the wizard in task 4.)

## 5. Library: queues, items, plain-language messages

- [ ] 5.1 **Ctrl+2**, then **Ctrl+N**. Name the new queue `Walkthrough` and click OK.
  The items list says "Nothing waiting in this queue" and tells you how to add things.
- [ ] 5.2 Click **New queue** again and give it the name of a queue you already have (for
  example `Walkthrough`). A message says in plain words that there's already a queue with that
  name. Click OK.
- [ ] 5.3 Select `Walkthrough`. Press **Ctrl+T** (Add text). Text: `Walkthrough test, please ignore.`
  Click OK. Then **Ctrl+Shift+T** (Add quote). Quote: `Small steps every day.` Click OK.
- [ ] 5.4 Drag **one photo** and **one text file** (any `.txt` file) from File Explorer onto the
  items list together. The photo is added. Under the list it says
  "Added 1. Skipped 1: … isn't a photo or video this app knows."
- [ ] 5.5 Click the photo in the list and press **Ctrl+↑** twice. It moves to the top.
- [ ] 5.6 With the photo selected, press **Enter**. The edit window opens. Give it the title
  `Walkthrough photo` and click OK.
- [ ] 5.7 Press **Space**. The preview opens and shows the photo the way it will be posted.
  Change the post type to **Story**, and the preview updates. Close the preview.
- [ ] 5.8 Select the quote and press **Delete**. Confirm with Yes. It's gone.
- [ ] 5.9 Click the `Walkthrough` queue on the left, so the keyboard is in the queue list, and
  press **Delete**. It asks about deleting the *queue*, not an item. Click **No**.

## 6. Schedule

- [ ] 6.1 **Ctrl+3**. Your weekly posting times are listed. If a table is empty, it says what
  to do inside the table.
- [ ] 6.2 Press **Ctrl+N**. The "New posting time" window opens. Choose **Every day**, a time
  2 hours from now (after 21:00, pick
  a time early tomorrow instead), post type **Text post**, queue **Walkthrough**, your Page, name
  `Walkthrough`. Click OK. The new row shows "Waiting: 1".
- [ ] 6.3 Click the new row and press **Enter**. The edit window opens. Click **Cancel**.
- [ ] 6.4 Press **Ctrl+Shift+N**. The "New one-off post" window opens. Click **Cancel**.

## 7. Upcoming: skip, undo, post now

- [ ] 7.1 **Ctrl+4**. The `Walkthrough` time is in the list under Today (or Tomorrow), with the
  walkthrough text.
- [ ] 7.2 Click it and press **Delete** (Skip this one). Confirm with Yes. It shows greyed out
  as "Skipped by you".
- [ ] 7.3 Click the skipped row and press **Ctrl+Z** (Undo skip). It's back.
- [ ] 7.4 Click it and click **Post now**. Confirm with Yes. Within about a minute the text
  `Walkthrough test, please ignore.` is on your Page. Under "Recently" it shows
  "Posted · open on Facebook". Click that link: the post opens in your browser.

## 8. Activity

- [ ] 8.1 **Ctrl+5**. The post from 7.4 is at the top.
- [ ] 8.2 Change "Show:" to **Problems and retries**. You see problems, or "No problems." inside
  the list. Set it back to **Everything**.
- [ ] 8.3 If the sidebar says "Activity (n)", press **Ctrl+M** (Mark all as seen). The number
  disappears.
- [ ] 8.4 Click **Open log folder**. File Explorer opens a folder with `itposts.log`.

## 9. Settings

- [ ] 9.1 **Ctrl+7**. The quote card preview shows your letters and name. Change "Small line at
  the bottom". The preview updates after a moment.
- [ ] 9.2 **Start with Windows** is ticked (as you left it in task 9).
- [ ] 9.3 Click **Keyboard shortcuts**. The same list as F1 opens. Close it.

## 10. Tray and closing

- [ ] 10.1 Press **Ctrl+W**. The window closes, and a pop-up says the app is still posting in the
  background. The tray icon is still there.
- [ ] 10.2 Click the tray icon. The window comes back.
- [ ] 10.3 Press **Ctrl+Q**. It asks whether to quit. Click **No**: nothing happens.
- [ ] 10.4 Press **Ctrl+Q** again and click **Yes**. The window and the tray icon go away.
- [ ] 10.5 Start it again with `py -m itposts.app`. Everything is still there.

## 11. Clean up

- [ ] 11.1 **Ctrl+3**. Select the `Walkthrough` weekly time and press **Delete**. Confirm.
- [ ] 11.2 **Ctrl+2**. Select the `Walkthrough` queue and click **Delete** under the queue list.
  Confirm.
- [ ] 11.3 On Facebook, delete the test post from 7.4 if you like.

## 12. Report back

Say **"Walkthrough passed"** if every box is ticked. Otherwise send the step numbers that went
wrong with a screenshot, plus the end of the log file:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 40
```

**If the app ever shows "Something went wrong":** it has caught an unexpected problem and saved
the details in the log. Click **Open log folder** and send me `itposts.log` (secrets are blanked
out in it). Posting carries on in the meantime.
