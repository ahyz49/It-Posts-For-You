# Inviting a friend: your steps and the message to send

## Part A: what you do (about 10 minutes)

1. **Ask your friend** if they'd like to try it for two weeks, and get:
   - the **Facebook account** that manages their Page (open their profile, copy the link from the
     address bar; it ends in their name or a number), and
   - whether their PC has **Windows 10 or 11**.
2. **Add them as a Tester** on your Facebook app:
   1. Open <https://developers.facebook.com/apps> → click **It Post For You**.
   2. Left menu: **App roles** → **Roles**.
   3. Click **Add people** → choose **Tester** → type their name, username or profile number → pick
     them → **Add**. They show as *pending* until they accept.
3. **Make their invite code:** in IT Posts For You: **Settings → Invite a friend**. Check the name
   box says *Ahmad Hussain* → **Copy**.
4. **Send them the message in Part B**, privately (WhatsApp/Messenger chat with only them). Paste
   the code where it says *PASTE THE CODE HERE*. Never post it in a group or anywhere public.
5. **Stay reachable** while they set up (about 20–30 minutes). If they get stuck, ask for a
   screenshot of the app window (never of Facebook's developer pages, which can show secrets).
6. **When they say it's working:** both of you delete the message with the code. In
   *App roles → Roles* they should now show as Tester (not pending).
7. Add them to `docs/beta/log.md` (or tell Claude their name, Windows version and Page).
8. **Check in** on day 1, 3, 7 and 14 (questions in `docs/beta/owner.md`).

## Part B: the message to send (copy everything between the lines)

---

Hi! Here's the app I told you about. It posts your photos, videos and texts to your Facebook Page
at times you choose. Setting it up takes about 20–30 minutes, once. Do it on your Windows PC, with
your web browser logged in to the Facebook account that manages your Page.

**Step 1: Accept my invitation (2 minutes)**
I've added you as a Tester on my Facebook app (that's what lets the program post for you).
1. Open https://developers.facebook.com/requests/
2. If Facebook asks you to register as a developer first, do it (it's free: accept, confirm your
   phone or email), then open the link above again.
3. You'll see an invitation for **It Post For You**: click **Confirm**.

**Step 2: Install the app (5 minutes)**
1. Open https://github.com/ahyz49/It-Posts-For-You/releases/latest
2. Under *Assets*, click **ITPostsForYou-Setup-….exe** to download it, then open it.
3. If Windows says **"Windows protected your PC"**: click **More info**, then **Run anyway**
   (normal for a new app that isn't signed yet).
4. Click **Next**, **Install**, **Finish**. Leave **Start IT Posts For You when I sign in** ticked.

**Step 3: Connect your Page (10–15 minutes)**
The app opens a setup window.
1. Choose **"I have an invite code from a friend"** → **Next**.
2. Paste this code into the box (Ctrl+V), then **Next**:

PASTE THE CODE HERE

3. The next page explains how to get a "token" from Facebook. In short:
   - Click the **Graph API Explorer** link in the window.
   - On the right, **Meta App**: choose **It Post For You**.
   - **User or Page**: choose **Get User Access Token**.
   - **Permissions**: add **pages_show_list**, **pages_manage_posts** and
     **pages_read_engagement** (type each name, pick it).
   - Click **Generate Access Token**. In Facebook's pop-up, continue as yourself, **tick your
     Page**, and click **Save**.
   - Copy the long text in the **Access Token** box (starts with *EAA*) and paste it into the app
     → **Next**.
4. Tick your Page → **Next**. It should say **✔ working**. Click **Finish**.

**Step 4: Add your posts and times (5 minutes)**
1. **Library** → **New queue** (e.g. *Morning photos*) → **Add photos or videos…** (or Add text /
   Add quote).
2. **Schedule** → **Add…** under *Weekly posting times* → choose days, time, post type, the queue
   and your Page → **OK**.
3. **Upcoming** shows what will go out. For a quick test: **Schedule** → *One-off posts* →
   **Add…** → a time 10 minutes from now → **OK**, and see it appear on your Page.

**Good to know**
- Closing the window keeps the app running by the clock (tray). Posts only go out while your PC is
  on and awake.
- When there's a new version, the app's Home screen shows a **Download** button. Please install it:
  fixes come that way.
- **If something goes wrong:** Settings → **Save a problem report**, and send me the file it puts
  on your Desktop (it has no passwords in it), plus a line about what happened.
- **Please delete this message once you're connected**: the code is private. And please don't
  send screenshots of Facebook's developer pages to anyone.

Full guide: https://github.com/ahyz49/It-Posts-For-You/blob/main/docs/friend-guide.md

Thanks for testing!

---
