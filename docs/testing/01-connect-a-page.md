# Test: connect a real Facebook Page (Phase 1, task 4)

This checks that IT Posts For You can connect to your Page and that the connection works.
**It posts nothing.** About 15 minutes. You need a Windows PC and a Facebook Page you manage.

Never paste your App Secret or tokens into a chat, email or document. You only type them
into the tool in step 4.

## 1. Install Python (skip if `py --version` already shows 3.12 or newer)

Download Python from https://www.python.org/downloads/windows/ and run the installer.
Tick **"Add python.exe to PATH"** and keep the **py launcher** option.

## 2. Install the test version

Open **PowerShell** (Start menu → type *PowerShell*) and run:

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

Check it worked:

```powershell
py -m itposts --version
```

It should print `IT Posts For You 0.1.1` (or newer).

## 3. Create your Facebook app and a token

1. Go to https://developers.facebook.com/apps → **Create App**. Choose the use case
   **Other**, then app type **Business**, and give it any name (for example "IT Posts For You").
2. In the app: **App settings → Basic**. Keep this tab open: you need the **App ID** and
   the **App Secret** (click *Show*).
3. Open https://developers.facebook.com/tools/explorer in a new tab:
   - top right, **Meta App**: pick the app you just made;
   - **User or Page**: choose **User Token**;
   - **Permissions**: add `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`;
   - click **Generate Access Token**, log in, and **tick your Page(s)** in the pop-up;
   - copy the long token from the **Access Token** box.

The token is only valid for about an hour, so do step 4 straight away.

## 4. Connect

```powershell
py -m itposts connect
```

It asks for:
- **App ID**: type or paste it, then press Enter;
- **App Secret**: copy it (App settings → Basic → Show → select → Ctrl+C), then just press
  **Enter** at the prompt. The tool reads what you copied and confirms with
  "App Secret received (32 characters)". Nothing secret is shown on screen.
- **User token**: copy the whole Access Token from Graph API Explorer, then press **Enter**.

(Don't press Ctrl+V at these prompts: in the classic PowerShell window it doesn't paste there.
If you did, no harm done: the tool notices and reads the clipboard instead.)

Then it lists your Pages. Type the number(s) to connect, or press Enter for all.

## 5. Check

```powershell
py -m itposts check
```

Each Page should show `OK`. Lines with `!` are warnings (it can still post);
lines with `✗` are problems.

## 6. Report back

Send back what `py -m itposts check` printed. It contains Page names but no secrets.
If anything failed, also send the last 20 lines of the log:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 20
```

Tokens and secrets are hidden in the log automatically.

## Where things are kept

- Tokens and App Secret: Windows **Credential Manager** → Windows Credentials → entries
  starting with `ITPostsForYou`.
- Everything else: `%LOCALAPPDATA%\ITPostsForYou`.
- To undo the test: delete that folder and those Credential Manager entries, and run
  `py -m pip uninstall it-posts-for-you`.
