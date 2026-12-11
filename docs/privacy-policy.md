# IT Posts For You: privacy policy

*Last updated: 11 December 2026*

IT Posts For You is a Windows desktop program that posts photos, videos, texts and quote images
to Facebook Pages on a schedule the user sets. This policy covers the program and the Facebook
app it connects through.

## What it handles and where it stays

- **Your content and schedule** (photos, videos, texts, queues, posting times) and the app's
  settings and logs are stored **only on your own computer**, in `%LOCALAPPDATA%\ITPostsForYou`.
- **The connection to your Facebook Pages** (Page access tokens) and the Facebook app's App Secret
  are stored only on your computer, in **Windows Credential Manager**.
- The program talks **only to Facebook** (to publish to the Pages you choose and to check that
  the connection works) and to **GitHub** (to see whether a new version is out). There is no
  other server: the people who make the program receive none of your data, content or tokens.
- The program uses these Facebook permissions only for the Pages you choose:
  `pages_show_list` (list the Pages you manage), `pages_read_engagement` (check a Page
  connection), `pages_manage_posts` (publish your posts).

## What is not done

- No data is sold, shared, or used for advertising or analytics.
- Nothing is read from your personal Facebook profile, friends or messages.

## Problem reports

If you choose **Settings → Save a problem report**, a zip file is saved on your computer with the
program's recent logs and settings, with secrets blanked out. It is sent to nobody unless you send
it yourself.

## Deleting your data

- In the program, **Pages → Remove** disconnects a Page and deletes its stored connection.
- Uninstalling the program (Windows Settings → Apps → IT Posts For You → Uninstall) and answering
  **Yes** to deleting your data removes everything it stored on your computer, including the
  entries in Windows Credential Manager.
- To remove the Facebook app's access from your account, open Facebook **Settings & privacy →
  Settings → Business integrations** (or **Apps and websites**) and remove it.

Posts that were published stay on your Facebook Page until you delete them there.

## Contact

Questions: open an issue at <https://github.com/ahyz49/It-Posts-For-You/issues>.
