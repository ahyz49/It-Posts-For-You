"""Everything the setup wizard says about Meta's website, in one place.

Meta changes its developer site now and then. When a button is renamed or a step moves, only this
file needs updating. Last checked against Meta's site: December 2026.
"""

APPS_URL = "https://developers.facebook.com/apps"
EXPLORER_URL = "https://developers.facebook.com/tools/explorer/"
PRIVACY_URL = "https://github.com/ahyz49/It-Posts-For-You/blob/main/docs/privacy-policy.md"

WELCOME = """
<p>This connects the app to your Facebook Page(s). It takes about 10 minutes, once.</p>
<p>Facebook only lets programs post to a Page through a <b>Facebook app</b>. Either you make your
own (free, a few clicks), or a friend who gave you this program lets you use theirs: they send you
an <b>invite code</b> and add you to their app as a <i>Tester</i>.</p>
<p>You will need:</p>
<ul>
<li>to be logged in to Facebook in your web browser, as someone who manages the Page;</li>
<li>this window and your browser side by side.</li>
</ul>
<p>The App Secret and the connection to each Page are kept in <b>Windows Credential Manager</b>,
never in a file. Never post them or an invite code anywhere public.</p>
"""

CREATE_APP = f"""
<ol>
<li>Open <a href="{APPS_URL}">{APPS_URL}</a> and click <b>Create app</b>.<br>
(First time? Facebook may ask you to register as a developer: accept and confirm your email.)</li>
<li><b>App name</b>: anything, for example <i>IT Posts For You</i>. <b>App contact email</b>: yours.
Click <b>Next</b>.</li>
<li><b>Use cases</b>: in the filter on the left choose <b>Content management</b>, tick
<b>Manage everything on your Page</b>, click <b>Next</b>.</li>
<li><b>Business</b>: choose <b>I don&#8217;t want to connect a business portfolio yet</b>, click
<b>Next</b>, then <b>Go to dashboard</b> / <b>Create app</b>. Enter your Facebook password if asked.</li>
<li>That&#8217;s all. The three permissions it needs already say <i>Ready for testing</i>.</li>
</ol>
<p>You don&#8217;t need App Review or to become a <i>Tech Provider</i>: you only post to your own
Pages. The next step switches the app to <i>Live</i>, so the public can see your posts.</p>
"""

APP_DETAILS = f"""
<p>In your app on developers.facebook.com: <b>App settings &#8594; Basic</b> (left menu).</p>
<ul>
<li><b>App ID</b>: the number at the top. Copy it into the first box.</li>
<li><b>App Secret</b>: click <b>Show</b> (enter your Facebook password if asked), copy it, and paste
it into the second box with <b>Ctrl+V</b>. It stays hidden here.</li>
</ul>
<p><b>Then, on the same page, make your posts public:</b></p>
<ol>
<li><b>Privacy Policy URL</b>: paste <i>{PRIVACY_URL}</i> (and the same link for <b>User data
deletion</b> if it asks). Set <b>Category</b> to <i>Business and pages</i> if it&#8217;s empty.
Click <b>Save changes</b>.</li>
<li>Switch <b>App mode</b> from <i>Development</i> to <b>Live</b> (a switch at the top of the page,
or <b>Publish</b> in the left menu).</li>
</ol>
<p>While an app is in <i>Development</i> mode, Facebook shows its posts only to you, not to your
followers.</p>
"""

TOKEN = f"""
<ol>
<li>Open the <a href="{EXPLORER_URL}">Graph API Explorer</a>.</li>
<li>On the right, <b>Meta App</b>: choose your app.</li>
<li><b>User or Page</b>: choose <b>Get User Access Token</b>.</li>
<li><b>Permissions</b>: add <b>pages_show_list</b>, <b>pages_manage_posts</b> and
<b>pages_read_engagement</b> (type each name in the box and pick it).</li>
<li>Click <b>Generate Access Token</b>. In Facebook&#8217;s pop-up, continue as yourself and
<b>tick the Page(s)</b> this app may post to, then <b>Save</b>.</li>
<li>Copy the long text in the <b>Access Token</b> box (it starts with <i>EAA</i>) and paste it
below with <b>Ctrl+V</b>.</li>
</ol>
<p>The token from the Explorer only lasts about an hour; the app swaps it straight away for a
connection that doesn&#8217;t expire.</p>
"""

INVITE = """
<p>Paste the code your friend sent you (it starts with <i>ITPOSTS-INVITE-1:</i>). It contains
their app&#8217;s ID and secret, so keep it private and delete the message once you&#8217;re
connected.</p>
<p>Your friend also adds you to their Facebook app as a <b>Tester</b>. Accept that first:
open <a href="https://developers.facebook.com/requests/">developers.facebook.com/requests</a>
(log in with the Facebook account that manages your Page) and click <b>Confirm</b>. If Facebook
asks you to register as a developer first, do it: it&#8217;s free.</p>
"""


def token_invited(owner: str) -> str:
    """The token steps for a friend using someone else's app (``owner`` is already HTML-escaped)."""
    return TOKEN.replace("choose your app.", f"choose <b>{owner}&#8217;s app</b> (it&#8217;s there once "
                         "you&#8217;ve accepted the Tester invitation).")


PICK = "<p>These are the Pages you manage. Tick the ones this app should post to.</p>"

DONE = "<p>Checking that each Page works…</p>"
