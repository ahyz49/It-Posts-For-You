# IT Posts For You: setup guide

IT Posts For You posts your photos, videos, Reels, Stories and texts to your Facebook Page on a
schedule you choose. It runs on your PC. Your content and your Facebook connection stay on your
PC; nothing goes through anyone else's server.

**You need:** a Windows 10 or 11 PC, a Facebook Page you manage, and about 20 minutes, once.
If a friend gave you this app, they may also have sent you an **invite code**: keep it handy.

## 1. Install

1. Open the [download page](https://github.com/ahyz49/It-Posts-For-You/releases/latest) and click
   **ITPostsForYou-Setup-….exe** under *Assets*.
2. Open the downloaded file. Windows may say **"Windows protected your PC"**. That's because the app
   isn't signed yet. Click **More info**, then **Run anyway**.
3. Click **Next**, **Install**, then **Finish**. No administrator password is needed. Leave
   **Start IT Posts For You when I sign in to Windows** ticked: posts only go out while the app
   is running.

## 2. Connect your Page (the app guides you)

The first time it opens, a setup window walks you through it step by step. Choose one way:

**With an invite code from a friend** (they let you use their Facebook app):

- your friend adds you to their Facebook app as a **Tester**. Accept it at
  [developers.facebook.com/requests](https://developers.facebook.com/requests/) while logged in to
  Facebook (if Facebook asks you to register as a developer first, do it: it's free);
- choose **I have an invite code from a friend** and paste the code;
- get a **token** from Facebook's Graph API Explorer (choose your friend's app there), tick your
  Page, paste the token in;
- tick the Page(s) to post to. The app checks that each one works.

**With your own Facebook app:**

- make your own free **Facebook app** on developers.facebook.com (a few clicks, no review);
- copy its **App ID** and **App Secret** into the setup window, and switch the app to **Live**
  (the setup window shows how: without it, only you can see your posts);
- get a **token** from Facebook's Graph API Explorer, tick your Page, paste the token in;
- tick the Page(s) to post to. The app checks that each one works.

The App Secret and your Page connection are stored in **Windows Credential Manager**. An invite
code contains your friend's App Secret: **keep it private**, never post it anywhere, and delete the
message once you're connected. If you made your own app, never send its App Secret to anyone.

## 3. Add content and posting times

- **Library:** click **New queue** (for example *Morning photos*), then drag photos and videos in
  from File Explorer, or add texts and quotes. Each queue posts from the top.
- **Schedule:** click **Add…** and choose the days, the time, the post type (photo, text, video,
  Reel, Story), the queue and the Page. For a single post on a set date use **One-off posts**.
- **Upcoming** shows the next two weeks. You can skip one, or post one right away.

Photos and videos that don't fit Facebook's sizes are fixed automatically (for example made 9:16 for
Reels and Stories). **Preview…** in the Library shows exactly what will be posted.

## 4. Leave it running

- Closing the window keeps the app running in the **tray** (the small icons by the clock).
- The PC must be **on and awake** at posting time. If it was off, the app posts what it missed
  once when it starts again (and tells you).
- Problems (a failed post, an empty queue, a Page to reconnect) show as a pop-up and on the **Home**
  and **Activity** screens.
- Press **F1** in the app for keyboard shortcuts.

## Updates

When a new version is out, the **Home** screen says so. Click **Download** and run the file. It
updates the app and keeps everything you set up.

## If something goes wrong

- **Pages** screen shows whether each Page works, and **Reconnect** fixes an expired connection.
- To get help, open **Settings → Save a problem report**. It saves a zip file on your Desktop with
  the app's recent logs and settings (secrets are blanked out; nothing is sent by itself). Send
  that file, with a line about what went wrong, to whoever gave you the app. Don't send
  screenshots of Facebook's developer pages, which can show an App Secret or a token.

## Uninstall

Windows **Settings → Apps → Installed apps → IT Posts For You → Uninstall**. It asks whether to
delete your content, posting times and saved Facebook connection too. Choose **No** to keep them
for a later reinstall. What was posted stays on Facebook either way.
