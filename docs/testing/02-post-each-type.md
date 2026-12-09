# Test: publish every post type to a real Page (Phase 1, task 5)

This publishes **six real posts** to a Page you choose: a photo, a text post, a feed video, a
Reel, a photo Story and a video Story. About 15 minutes. Afterwards you can delete them on
Facebook (Stories disappear by themselves after 24 hours).

Use a Page where test posts are OK. If you'd rather not post on your main Page, create a test
Page on Facebook, then run `py -m itposts connect` again with a fresh token and tick it.

## 1. Update the tool

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

```powershell
py -m itposts --version
```

It should print `IT Posts For You 0.2.0` (or newer).

## 2. Download the sample files

These small files already meet Facebook's rules (task 6 will fix your own files automatically;
until then use these). In PowerShell:

```powershell
mkdir $HOME\itposts-test -Force; cd $HOME\itposts-test
```

```powershell
$base = "https://raw.githubusercontent.com/ahyz49/It-Posts-For-You/main/docs/testing/media"
"test-photo.jpg","test-story.jpg","test-reel.mp4","test-story-video.mp4","test-feed-video.mp4" | ForEach-Object { Invoke-WebRequest "$base/$_" -OutFile $_ }
```

```powershell
dir
```

You should see the five files.

## 3. Publish one of each

Replace `Ahmad Hussain` with your Page's name if it differs (`py -m itposts pages` lists them).
Run the commands one at a time and wait for each to finish. Videos can take a minute or two.

**Photo with title and description**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type photo --file test-photo.jpg --title "Test photo" --description "Posted by IT Posts For You."
```

**Text post**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type text --text "Test text post from IT Posts For You."
```

**Feed video with title and description**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type video --file test-feed-video.mp4 --title "Test video" --description "Posted by IT Posts For You."
```

**Reel**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type reel --file test-reel.mp4 --description "Test reel #ITPostsForYou"
```

**Photo Story**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type story --file test-story.jpg
```

**Video Story**

```powershell
py -m itposts post-now --page "Ahmad Hussain" --type story --file test-story-video.mp4
```

Each should end with `Published. Post id ...` and a `See it at ...` link.

## 4. Report back

Send a screenshot of the PowerShell window (it contains no secrets), and tell me whether each
post looks right on your Page: the photo with its text above it, the text post, the video with
its title, the Reel, and both Stories.

If something fails, the error message says why; also send the last 30 log lines:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 30
```
