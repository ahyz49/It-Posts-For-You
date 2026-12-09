# Test: the media fixer (Phase 1, task 6)

The tool now fixes photos and videos before posting them. This test tries it on **your own
files**, then posts one fixed Reel. About 10 minutes.

## 1. Update the tool

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

```powershell
py -m itposts --version
```

It should print `IT Posts For You 0.3.0` (or newer). The update downloads ffmpeg (about 30 MB) once.

## 2. Fix your own files (nothing is posted)

`itposts fix` saves a fixed copy next to the original, named like `photo-story-fixed.jpg`, and
lists every change. Your original is never changed. Open the fixed copies and check they look right.

Copy a few files from your phone into `C:\Users\cp\itposts-test` and go there:

```powershell
cd $HOME\itposts-test
```

Try as many of these as you have files for (change the file names to yours):

**A phone photo (HEIC or JPG) as a Story**: it should become a 9:16 picture

```powershell
py -m itposts fix --type story --file IMG_1234.HEIC
```

**A landscape (sideways) video as a Reel**: it should get a blurred background above and below

```powershell
py -m itposts fix --type reel --file test-feed-video.mp4
```

**A long phone video (over 90 seconds) as a Reel**: it should be cut to 1:30

```powershell
py -m itposts fix --type reel --file my-long-video.mp4
```

**A video already filmed upright (9:16)**: probably "Nothing to fix"

```powershell
py -m itposts fix --type reel --file test-reel.mp4
```

## 3. Post one fixed Reel

This posts the landscape test video as a Reel; the tool fixes it automatically first:

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type reel --file test-feed-video.mp4 --description "Fixed reel test"
```

It should list the changes (`placed 1280x720 on a blurred 9:16 background ...`) and then end
with `Published.` Check the Reel on your Page.

## 4. Report back

Send a screenshot of the PowerShell window, and tell me whether the fixed files looked right
(nothing stretched, nothing important cut off, upright, sound OK). If something fails, also send:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 30
```
