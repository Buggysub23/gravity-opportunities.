# Gravity & cosmology opportunities

A small website that lists open **conferences, workshops, schools, internships and PhD positions** worldwide in:

gravitational waves and tests of General Relativity · waveform systematics · early-Universe cosmology · modified gravity · black holes · dark energy and dark matter · gravitational collapse · numerical relativity · pulsar timing arrays · multi-messenger astronomy · neutron stars and compact binaries · gravitational physics generally.

Each listing shows the deadline, format (in person, online or hybrid), fee, funding, and whether master's students and international applicants can apply ("not stated" when the official page doesn't say). It sorts by nearest deadline, lets you search and filter by type, topic, region, format, deadline and "open to master's students", marks what is new since your last visit, offers an add-to-calendar file for each deadline, and hides anything whose deadline or start date has passed. Every morning a free GitHub Actions job fetches new listings and saves them, so the site updates itself. It needs no server, no paid service and no API keys.

## What is in this folder

| Path | What it does |
|---|---|
| `index.html`, `assets/` | The website (plain HTML, CSS and JavaScript). |
| `data/manual.json` | Hand-checked entries. Edit this file to add or fix an entry; the daily job never overwrites it. |
| `data/listings.json` | The list the website shows. The daily job rewrites it. |
| `feed.xml` | RSS feed of the newest listings. The daily job rewrites it. |
| `scraper/update.py` | The daily job: reads the sources, keeps matching topics, removes duplicates and expired items. Python standard library only. |
| `scraper/test_update.py`, `scraper/fixtures/` | Offline tests that run before every update. |
| `.github/workflows/update.yml` | Runs the job every day at 00:30 UTC, whenever `data/manual.json` or the script changes, and by hand. |

## Setting it up on GitHub (about 10 minutes)

1. **Create a repository.** On github.com, click **New repository**. Give it a name, for example `gravity-opportunities`, choose **Public** (free GitHub Pages needs a public repository), and click **Create repository**.
2. **Upload the files.** On the new repository's page, click **uploading an existing file**. Drag in everything from this folder, including the hidden `.github` folder and the `.nojekyll` file, then click **Commit changes**.
   *Tip:* the web uploader can skip folders whose names start with a dot. After uploading, check that `.github/workflows/update.yml` exists. If it doesn't, click **Add file → Create new file**, type `.github/workflows/update.yml` as the name, paste the file's contents, and commit.
3. **Let the daily job save its results.** Go to **Settings → Actions → General**. Under **Workflow permissions**, pick **Read and write permissions** and click **Save**.
4. **Turn on the website.** Go to **Settings → Pages**. Under **Build and deployment**, set **Source** to **Deploy from a branch**, branch **main**, folder **/ (root)**, and click **Save**.
5. **Run the first update now.** Open the **Actions** tab. If GitHub asks, click **I understand my workflows, go ahead and enable them**. Click **Update listings → Run workflow → Run workflow**. It takes a minute or two. When it shows a green tick, the automatic sources have been added.
6. **Open your site.** The address is `https://YOUR-GITHUB-USERNAME.github.io/REPOSITORY-NAME/` (it is also shown on the Settings → Pages screen). The first time can take a few minutes to appear.

From then on it updates every morning by itself.

## Filters for students

**For master's students** (one tap at the top of the filters) shows schools, internships and PhD positions unless they say master's students can't apply, plus conferences and workshops that mention student places, student rates or student grants. **Funded or free only** keeps listings whose announcement mentions a stipend, travel or lodging support, or free attendance.

## Subscribing to new listings

The site also has an RSS feed at `https://YOUR-GITHUB-USERNAME.github.io/REPOSITORY-NAME/feed.xml` (there is a **Subscribe** link at the top of the page). To get new listings in a reader app, open Feedly or Inoreader, choose **Follow** or **Add feed**, and paste that address.

## Where the daily listings come from

| Source | What it gives | How it is read |
|---|---|---|
| [INSPIRE-HEP conferences](https://inspirehep.net/conferences) | Upcoming meetings in the "Gravitation and Cosmology" and "Astrophysics" categories (astrophysics ones only if they match your topics) | Public JSON API |
| [INSPIRE-HEP jobs](https://inspirehep.net/jobs) | Open PhD, master's and undergraduate positions tagged gr-qc or astro-ph that match your topics | Public JSON API, with real deadlines |
| [Hyperspace](https://hyperspace.uni-frankfurt.de/) (the GR community board) | Conferences, workshops, schools and PhD ads | RSS feeds; dates and deadlines are read from the text |
| [LISA Consortium news](https://www.lisamission.org/category/news/conferences/) | Gravitational-wave conferences and schools | RSS feed; dates read from the titles |
| Institute Indico servers (ICTP, EGO/Virgo/ET, Perimeter, Nikhef, Nordita, GSSI, Niels Bohr Institute, Kavli IPMU, IN2P3, CNRS mathematics) | Public conferences, workshops and schools at those institutes | Each server's public calendar export (`events.ics`); internal meetings, seminars and committee events are left out, and an event must have the topics in its title |

New sources are read only where the site's `robots.txt` allows it, and ICTP only at the hours its `robots.txt` asks for (20:00 to 08:00 UTC); otherwise the job skips that site and keeps what it had. Sources that were considered and left out: EURAXESS (its robots.txt blocks job pages and its API for robots), FindAPhD (no public feed or API offered), the AAS Job Register (no public feed found), KITP (no feed; its programmes already arrive through INSPIRE), jobs.ac.uk (its feed addresses returned "not found"; the code is ready in `src_jobsac` if a working address turns up), the DESY Indico server (its robots.txt does not allow it), and the SISSA and IFIC Indico servers (their security certificates failed to verify).

Plus everything in `data/manual.json`.

Rules the job follows:
- **Topics:** keyword matching. For INSPIRE meetings and Indico events the title (or INSPIRE keywords) must match, so particle-physics meetings that only mention dark matter or cosmology in passing are left out. Otherwise the title and description are used (see `TOPICS` in `scraper/update.py`; add words there to widen it).
- **Duplicates:** the same official link (ignoring `www`, `http/https`, trailing slashes and tracking tags), or the same title and start date, counts as one entry. Hand-checked entries win.
- **Expiry:** an entry disappears once its deadline, start date or end date has passed. An entry with no dates at all is dropped 120 days after it first appeared.
- **A source that fails** on a given day keeps its entries from the previous day, so nothing disappears because one website was down. The footer of the site shows which sources worked on the last run.

Deadlines read automatically from announcements can occasionally be wrong. Always confirm on the official page before you apply.

## Adding an entry by hand

Add a block like this inside `"items"` in `data/manual.json` (GitHub lets you edit the file in the browser with the pencil icon):

```json
{"type":"school","title":"Example School on Black Holes","host":"Example Institute","location":"Geneva","country":"Switzerland","region":"Europe","start":"2027-06-01","end":"2027-06-10","deadline":"2027-03-01","deadline_note":"Application","eligibility":"Master's and PhD students","topics":["bh","gw"],"url":"https://example.org/school"}
```

- `type`: `conference`, `workshop`, `school`, `internship` or `phd`
- `topics`: any of `gw`, `tests`, `waveform`, `early`, `modgrav`, `bh`, `dark`, `collapse`, `general`
- `region`: `Europe`, `Asia`, `North America`, `Latin America`, `Oceania`, `Africa` or `Online`
- Dates are `YYYY-MM-DD`; use `null` when unknown. The link must start with `https://`.

The change shows on the site after the next daily run, or straight away if you run **Actions → Update listings → Run workflow**.

## Safety and privacy

- Text from the sources is always shown as plain text, never as web-page code, and only `https://` links are made clickable.
- The page loads nothing from other websites: no outside scripts, fonts, trackers or analytics. A content security policy in `index.html` blocks anything else.
- The "New" labels, your filters and the list of listings you've seen are kept only in your own browser.
- The daily job uses no third-party actions and no secrets. It uses GitHub's built-in short-lived token, limited to writing this repository's files, and it only changes `data/listings.json`.

## If the daily job stops

GitHub pauses scheduled jobs in a repository that has had no activity for 60 days. The daily commits normally count as activity, but if you ever see a "This scheduled workflow is disabled" notice on the Actions tab, click **Enable workflow**.

## Running it on your own computer (optional)

```
python3 -m unittest discover -s scraper
python3 scraper/update.py
python3 -m http.server 8000
```

Then open http://localhost:8000.
