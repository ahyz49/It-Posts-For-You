# Test: quote cards and Story text (Phase 1, task 7)

Two new things: **quote cards** (your text on a branded picture, like the old poster made) and
**Story text** (the optional title and description drawn onto Story photos and videos). About
10 minutes.

## 1. Update the tool

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

```powershell
py -m itposts --version
```

It should print `IT Posts For You 0.4.0` (or newer).

```powershell
cd $HOME\itposts-test
```

## 2. Set your branding (nothing is posted)

The monogram (1–3 letters in a gold ring), a name under it and a small line near the bottom.
Change them to whatever you like; leave any out with `""`:

```powershell
py -m itposts brand --monogram "AH" --name "Ahmad Hussain" --watermark "Follow for daily motivation"
```

## 3. Make a quote card to look at (nothing is posted)

```powershell
py -m itposts quote --text "Start where you are. Use what you have. Do what you can."
```

It saves `quote-feed.jpg` and `quote-story.jpg` in this folder. Open them: same quote, matching
background, one for the feed and one for Stories. Try a very long quote too; the text should get
smaller and always fit.

Optional: put some of your own photos in the backgrounds folder and make the card again; it
will use one of them behind the quote:

```powershell
explorer "$env:LOCALAPPDATA\ITPostsForYou\backgrounds"
```

## 4. Story text on a photo (nothing is posted)

```powershell
py -m itposts fix --type story --file test-photo.jpg --title "Weekend sale" --description "Everything 20% off until Sunday."
```

Open `test-photo-story-fixed.jpg`: the photo as a 9:16 Story with the title and description at
the bottom on a dark fade.

## 5. Post them

**A quote card to the feed** (the title goes above it as post text):

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type photo --quote "Start where you are. Use what you have. Do what you can." --title "Daily motivation"
```

**A quote card as a Story:**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type story --quote "Start where you are. Use what you have. Do what you can."
```

**A video Story with text on it:**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type story --file test-feed-video.mp4 --title "Weekend sale" --description "Everything 20% off until Sunday."
```

## 6. Report back

Send a screenshot of the PowerShell window and tell me how the quote cards and the Story text
look on Facebook (and on your phone, if you can check there). If something fails, also send:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 30
```
