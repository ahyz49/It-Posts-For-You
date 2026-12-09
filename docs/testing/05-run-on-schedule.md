# Test: posting by itself, on schedule (Phase 1, task 10)

The whole engine together: you add content to a queue, set a posting time a few minutes ahead,
start `itposts run`, and it posts by itself. About 20 minutes, most of it waiting.

## 1. Update the tool

```powershell
py -m pip install --upgrade https://github.com/ahyz49/It-Posts-For-You/archive/refs/heads/main.zip
```

```powershell
py -m itposts --version
```

It should print `IT Posts For You 0.7.0` (or newer).

```powershell
cd $HOME\itposts-test
```

## 2. Add content to a queue

One photo and one quote into a queue called "Test" (the tool copies files into its own library,
so you can move or delete the originals later):

```powershell
py -m itposts add --queue "Test" --file test-photo.jpg --title "Scheduled photo" --description "Posted by itself."
```

```powershell
py -m itposts add --queue "Test" --quote "Small steps every day."
```

```powershell
py -m itposts queue show "Test"
```

## 3. Set the posting times

Look at the clock on your PC. Choose a time **5 minutes from now**. In the commands below,
replace `17:45` with your time (24-hour format, e.g. 5:45 PM is `17:45`).

A weekly slot that posts a photo from the queue every day at that time:

```powershell
py -m itposts slot add --days every --time 17:45 --type photo --queue "Test" --page "Ahmad Hussain" --name "E2E test"
```

And a one-off text post 3 minutes after that (replace the date and time with today's date and your time + 3 minutes):

```powershell
py -m itposts schedule --at "2026-12-09 17:48" --type text --page "Ahmad Hussain" --text "This one-off post was scheduled."
```

## 4. Look ahead (nothing is posted)

```powershell
py -m itposts dry-run --days 2
```

It should list: your photo slot today (the test photo), the one-off text post, and the slot
again tomorrow (the quote card), then marked `!` the day after: the queue will be empty.

## 5. Run it

```powershell
py -m itposts run
```

Leave the window open. It shows what's coming up, then:

- at your slot time: `Posted: Posted the photo to Ahmad Hussain.` and, because the queue is now
  down to its last item, a **Windows notification** "Content running low" in the corner of the
  screen;
- 3 minutes later: `Posted: Posted the text to Ahmad Hussain.`

Check both posts on your Page. Then stop it with **Ctrl+C**.

**Also try:** run `py -m itposts run` in a second PowerShell window while the first is still
running. It should refuse ("already running"), so two copies can never post the same thing.

## 6. Clean up (important)

Remove the test slot, or it will post every day at that time:

```powershell
py -m itposts slot list
```

```powershell
py -m itposts slot remove 1
```

(Use the number `slot list` shows.)

## 7. Report back

```powershell
py -m itposts log
```

Send a screenshot of the run window and of `itposts log`, and tell me whether the Windows
notification appeared. If something failed, also send:

```powershell
Get-Content "$env:LOCALAPPDATA\ITPostsForYou\logs\itposts.log" -Encoding UTF8 -Tail 30
```
