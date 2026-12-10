# IT Posts For You

A Windows desktop app that publishes photos, text posts, feed videos, Reels and Stories to
one or more Facebook Pages on a schedule you pick from drop-down menus.

**To use it:** download `ITPostsForYou-Setup-<version>.exe` from the
[Releases page](https://github.com/ahyz49/It-Posts-For-You/releases/latest) and follow the
[setup guide](docs/friend-guide.md).

Status: friend beta (Phases 1–3 done; see `docs/beta/owner.md`). See `PROJECT.md`, `ROADMAP.md`, `PLANNING.md`
and `CHANGELOG.md`.

## Development

```bash
python -m pip install -e ".[dev]"
```

```bash
ruff check .
```

```bash
pytest
```

Run the app from source with `python -m itposts.app`, or the command line with `python -m itposts`.

## Building the installer

GitHub Actions builds and tests `ITPostsForYou-Setup-<version>.exe` on every push to `main`
(`.github/workflows/build.yml`). On a Windows PC with Python 3.12+ and Inno Setup 6:

```powershell
python -m pip install . pyinstaller
```

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

To publish a release: set `__version__` in `src/itposts/__init__.py`, add its section to
`CHANGELOG.md`, push, then push the tag `v<version>`, or run the Release workflow on main from
the Actions tab (it makes the tag). `.github/workflows/release.yml` builds, tests and publishes it.
