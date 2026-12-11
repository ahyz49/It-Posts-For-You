# Changes

Each release's section becomes its notes on the GitHub Releases page.

## 0.21.1

- **Update check fix:** "Check now" could say *GitHub answered 403*. GitHub allows only 60 such
  checks an hour per internet address, and many homes share one address. When that happens the app
  now reads the releases page instead, so it still finds new versions.

## 0.21.0

For the friend beta.

- **Invite a friend:** Settings → Friends → **Invite a friend** makes a private code that lets a
  friend connect their own Page through your Facebook app (add them as a Tester on your app first).
  The code is hidden until you click Show, and the clipboard is cleared 2 minutes after copying.
- **Setup with an invite code:** the setup window has a new choice, **I have an invite code from a
  friend**, which skips making a Facebook app.
- **Problem report:** Settings → **Save a problem report** saves a zip on your Desktop with the
  app's recent logs and settings to send to whoever helps you. Secrets are blanked out and nothing
  is sent by itself.
- The Settings screen scrolls on small screens instead of making the window taller than the screen.
- **Setup fix:** the setup window now has you switch your Facebook app to **Live** (with a privacy
  policy link). While an app is in Development mode, Facebook shows its posts only to you, not to
  your followers. If you made your own app with an earlier version, switch it to Live now:
  developers.facebook.com → your app → App settings → Basic → Privacy Policy URL
  `https://github.com/ahyz49/It-Posts-For-You/blob/main/docs/privacy-policy.md` → Save, then App
  mode → Live.

## 0.20.0

The first version with an installer.

- **Install with a double-click:** `ITPostsForYou-Setup-0.20.0.exe` installs the app for your
  Windows user (no administrator rights needed), adds it to the Start menu and starts it with
  Windows. Running a newer Setup later updates the app and keeps everything you set up.
- **New-version notice:** the Home screen shows when a new version is out, with a Download
  button (Settings: switch it off, or "Check now").
- **Licences:** Settings → About → Licences lists the software the app is built with.
- Everything from the desktop app: setup wizard, Library, Preview, Schedule, Upcoming, Activity,
  Pages, Settings, tray icon, keyboard shortcuts (F1).
