# Running the friend beta (for you, the owner)

Two weeks, 2–3 friends, each posting to their own Page through **your** Facebook app. You add them
as Testers on the app and give each one a private invite code. Problems go into
[`log.md`](log.md) and get fixed in new versions, which their app announces by itself.

> Before any screenshot: close or cover any Facebook or Graph API Explorer tab.

## Before you start

- [x] Your Facebook app is **Live** (done 11 Dec 2026), so posts made through it are public. While
  an app is in Development mode, Facebook shows its posts only to people with a role on the app.
  Friends using your app don't need to do anything about this.
- [ ] You're on the latest version (Settings → About). Friends download the same one.
- [ ] Pick friends who manage a Facebook Page, use a Windows 10 or 11 PC that's on at posting
  times, and will tell you when something looks wrong. You're on Windows 10, so at least one
  friend on **Windows 11** is ideal.

## Adding a friend (about 10 minutes each)

1. **Make them a Tester.** On [developers.facebook.com/apps](https://developers.facebook.com/apps)
   open your app → **App roles** → **Add people** → **Tester**, and enter their Facebook name or
   ID. Use the Facebook account that manages their Page. (Up to 50 testers.)
2. **Make their invite code.** In the app: **Settings → Friends → Invite a friend**. Check your
   name, click **Copy**.
3. **Send it privately**: in person, or a direct message to them only. Never in a group, a post,
   an email list or a screenshot. The clipboard is cleared 2 minutes after copying.
4. **Send them the guide**: the download link
   `https://github.com/ahyz49/It-Posts-For-You/releases/latest` and the setup guide
   `https://github.com/ahyz49/It-Posts-For-You/blob/main/docs/friend-guide.md`.
5. **They:** accept the Tester invite at developers.facebook.com/requests, install, choose
   **I have an invite code from a friend**, and follow the setup window.
6. Once they're connected, **both of you delete the message** with the code.
7. Add them to the table in [`log.md`](log.md).

**What the code gives away:** your app's App ID and App Secret. With them, someone can use your
Facebook *app* (not your Facebook account, not your Pages). That's why it goes only to people you
trust, privately.

## Check-ins

| Day | Ask them |
|---|---|
| 1 | Did install and setup work? Did the first scheduled post go out? Anything confusing? |
| 3 | Any pop-ups about problems? Is the PC on at posting times? |
| 7 | Anything missed, posted twice, or looking wrong on the Page (cropping, quality)? |
| 14 | Would they keep using it? What would they change? What was hardest? |

## When something goes wrong

1. Ask them for a **problem report**: Settings → **Save a problem report** saves a zip on their
   Desktop. It holds logs and settings with secrets blanked out. They send you the file.
2. Ask what they did and what they expected, and for a screenshot of the app (not of Facebook's
   developer pages).
3. Write it in [`log.md`](log.md) and give the report to Claude. The fix comes as a new version;
   their app shows "Version X is available" on Home within a few hours.

## Publishing a fix

Claude bumps the version and updates `CHANGELOG.md`. Then you: GitHub → **Actions** → **Release** →
**Run workflow** (branch main). About 15 minutes later it's on the Releases page and everyone's app
announces it.

## After the beta

- Tick ROADMAP Phase 4 when 2–3 friends ran it for two weeks and every problem is fixed or written
  down as a known limit.
- **Testers are meant for testing.** For long-term use, friends either make their own Facebook
  app (the setup window still offers that, and their content and schedule stay) or wait for the
  paid "Log in with Facebook" route.
- **Resetting your App Secret** (App settings → Basic → App Secret → Reset) is what you do if the
  code ever leaks. Meta calls resetting disruptive and doesn't say exactly what stops working, so
  expect everyone using your app to need a new invite code and **Pages → Reconnect** afterwards.
  Your own copy needs the new secret too (Pages → Reconnect → "My Facebook app is already made").
- Remove testers who stopped (App roles → their name → Remove).
