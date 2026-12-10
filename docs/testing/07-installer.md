# Test: the installer, updates and uninstalling (Phase 3)

You move from the copy you installed with `pip` to the real installed app, as a friend would
install it. Your Pages, queues and schedule carry over: both copies use the same data folder.
About 25 minutes. Tick each box as you go. If a step goes wrong, stop and send its number with a
screenshot.

> Before any screenshot: close or cover any Facebook or Graph API Explorer tab.

## 0. Publish the release (once)

- [ ] 0.1 On GitHub, open the repository's **Actions** tab → **Release** (left list) → **Run
  workflow** → leave *Branch: main* → **Run workflow**. Wait about 15 minutes for the green tick.
  (It builds and tests the installer on Windows, then publishes it with the tag `v0.20.0`.)

## 1. Download

- [ ] 1.1 Quit your current copy: right-click its tray icon → **Quit (stops posting)**.
- [ ] 1.2 Open the [download page](https://github.com/ahyz49/It-Posts-For-You/releases/latest).
  It shows **IT Posts For You 0.20.0** with notes. Under *Assets* click
  `ITPostsForYou-Setup-0.20.0.exe` to download it.

(The "new version is available" notice can only be seen once there's a version after 0.20.0. The
automatic checks test it with pretend answers; you'll see it for real at the next update.)

## 2. Install

- [ ] 2.1 Open the downloaded file. If Windows says "Windows protected your PC", click
  **More info** → **Run anyway**. (That warning is expected until the app is signed.)
- [ ] 2.2 No administrator (UAC) prompt appears. The page "Select Additional Tasks" has
  **Start IT Posts For You when I sign in to Windows** ticked. Click **Next**, **Install**.
- [ ] 2.3 Leave **Open IT Posts For You now** ticked and click **Finish**. The app opens with
  your Page, queues and schedule, just as before. The bar at the bottom says `0.20.0`.
- [ ] 2.4 The Start menu has **IT Posts For You**.
- [ ] 2.5 **Settings → About** says "Free edition: everything included". **Licences** opens a long
  text file listing Python, Qt, FFmpeg, Pillow and the others. **Check now** says
  "You have the newest version (0.20.0)."

## 3. Check the installed copy from PowerShell

```powershell
Start-Process "$env:LOCALAPPDATA\Programs\IT Posts For You\ITPostsForYou.exe" -ArgumentList "--self-test", "--report", "$env:TEMP\itposts-selftest.txt" -Wait; Get-Content "$env:TEMP\itposts-selftest.txt"
```

- [ ] 3.1 Every line starts with `ok` and the last one says "All checks passed." (It works in a
  temporary folder and doesn't touch your data.)

```powershell
(Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run")."IT Posts For You"
```

- [ ] 3.2 It shows the installed `ITPostsForYou.exe` with `--background` (no longer `pythonw.exe`).

## 4. Starts with Windows

- [ ] 4.1 Restart the PC (or sign out and in). After signing in the tray icon appears by itself,
  without the window. Click it: Home says "Posting is on".

## 5. Running Setup again while the app runs

- [ ] 5.1 With the app running, open `ITPostsForYou-Setup-0.20.0.exe` again and install. The app
  closes by itself during the install (no "close the app first" message) and opens again at
  **Finish**. Everything is still there.

## 6. Uninstall and reinstall (keeping your data)

- [ ] 6.1 Windows **Settings → Apps → Installed apps → IT Posts For You → ⋯ → Uninstall**. No
  administrator prompt appears. It asks "Also delete your content, posting times, settings and the
  saved Facebook connection?" **Click No.**
- [ ] 6.2 The app and its Start-menu entry are gone, and the tray icon disappeared.
- [ ] 6.3 Install again with the same Setup file. The app opens with your Page, queues and schedule
  still there, and the Pages screen still says **Working**. Nothing had to be reconnected.

## 7. Optional: a fresh Windows

If your Windows is **Pro**, you can try a completely fresh Windows with **Windows Sandbox**
(Start → "Turn Windows features on or off" → tick **Windows Sandbox** → restart). In the Sandbox:
copy the Setup file in, install it, and check that the app opens with the **setup wizard**
("Connect your Facebook Page"). Close the Sandbox afterwards (it forgets everything). Skip this
if you don't have Windows Pro: a friend's first install covers it in the beta.

- [ ] 7.1 (optional) The Sandbox install opened the setup wizard.

## 8. Tidy up the old copy

The pip copy isn't needed any more. Remove it so only the installed app runs:

```powershell
py -m pip uninstall -y it-posts-for-you
```

## Report back

Say **"Installer test passed"** if every box is ticked, or send the step numbers that went wrong.
