# TehPUG Official Website

Bilingual (**Persian `/fa/`** & **English `/en/`**) static website for **TehPUG (Tehran Python User Group)**, built with a lightweight Python 3.11+ generator (`build.py`) and hosted for free on **GitHub Pages**.

---

## Quick Start (Local Preview)

Using `uv` (recommended):
```bash
uv run --with-requirements requirements.txt build.py
python3 -m http.server -d dist 8000
```

Or using standard `pip`:
```bash
pip install -r requirements.txt
python3 build.py
python3 -m http.server -d dist 8000
```

Then open [http://localhost:8000/fa/](http://localhost:8000/fa/) or [http://localhost:8000/en/](http://localhost:8000/en/).

---

## How to Add a New Session (in 2 Minutes)

Anyone in the organization can add or update a session via Pull Request — no HTML or CSS knowledge required:

1. Create a new `.md` file in `sessions/`, e.g. `sessions/088-my-topic.md`.
2. Copy this template and fill in the details:

```yaml
---
number: 88
date: 2027-01-15          # ISO date (YYYY-MM-DD). Future dates appear under "Upcoming Meetup" automatically!
time: "18:00 - 20:30"
venue:
  fa: "سالن همایش‌های یاس، تهران"
  en: "Yas Conference Hall, Tehran"
  map_url: "https://maps.google.com/?q=35.7147,51.4258"
registration_url: "https://evand.com/events/tehpug-88"   # optional
speakers:
  - "نام ارائه‌دهنده"
speakers_en: ["Speaker Name"]  # optional English names in the same order as speakers
poster: "assets/posters/session-88.png"  # optional event poster image
slides_url: ""
sponsors:                 # 0, 1, or multiple sponsors
  - name:
      fa: "نام اسپانسر"
      en: "Sponsor Name"
    role:
      fa: "میزبان فضا"    # or "حامی پذیرایی" / "حامی مالی"
      en: "Venue Host"    # or "Catering Sponsor" / "Financial Sponsor"
    logo: "assets/sponsors/example.svg"  # optional; PNG is supported too, or omit if no logo is available
    url: "https://example.com"
title:
  fa: "عنوان فارسی جلسه"
  en: "English Session Title"
content:
  fa: |
    توضیحات جلسه به صورت **Markdown**...
  en: |
    Session description in **Markdown**...
---
```

3. If the session has a poster, copy it into `assets/posters/` and name it with the session number, for example `assets/posters/session-88.png`. Set `poster` in the session frontmatter to that exact path:

   ```yaml
   poster: "assets/posters/session-88.png"
   ```

   If there is no poster, omit the `poster` field. The poster path must point to a file inside `assets/`.
4. If the session has a sponsor logo, place the `.svg` or `.png` file in `assets/sponsors/` and set `logo` to its exact path. The logo is optional.
5. Run `python3 build.py` to validate and build both language versions. Then commit and open a Pull Request to `main`. Once merged, GitHub Actions automatically builds `dist/` and deploys to GitHub Pages.

---

## How to Update Other Site Content

### Organizers

Edit `organizers.yaml` and add a person under either `current:` or `past:`. Keep names, roles, and tenure bilingual. If a date or role is unknown, leave it empty instead of guessing. Every card uses `assets/images/organizer-placeholder.png` by default. To add or replace a person's photo, put their square image under `assets/images/organizers/` and set `image` to its path:

```yaml
  - name:
      fa: "نام برگزارکننده"
      en: "Organizer Name"
    role:
      fa: ""
      en: ""
    tenure:
      fa: ""
      en: ""
    image: "assets/images/organizers/organizer-name.jpg"  # optional; omit to use the default avatar
    linkedin: ""  # optional
```

### Events and Conferences

Edit the `events:` list in `events.yaml`. These are community highlights and conferences, not individual TehPUG sessions. Add one item with Persian and English text:

```yaml
  - title:
      fa: "نام رویداد"
      en: "Event Name"
    category:
      fa: "کنفرانس"
      en: "Conference"
    date_label:
      fa: "سالانه"
      en: "Annual"
    location:
      fa: "تهران، ایران"
      en: "Tehran, Iran"
    summary:
      fa: "توضیح کوتاه رویداد."
      en: "A short event description."
    url: "https://example.com"
```

### Site Copy, Links, and Branding

Edit `site.yaml` for the text and settings shared across pages. Keep user-facing text under both `fa:` and `en:`:

- **Home page:** `hero`, `stats`, `sponsorship`, `sponsors_wall`, and `recent`
- **Navigation and shared brand:** `site_name`, `short_name`, `brand_subtitle`, `tagline`, and `nav`
- **Page labels:** `archive`, `session_page`, `organizers_page`, `events_page`, and `footer`
- **Mailing-list guide:** `mailing_list_page` in `site.yaml`; keep the summary and policies current in both languages. The signup, Telegram group, and source-guide links are top-level settings there.
- **Contact and social links:** top-level `sponsor_email`, `github_url`, `telegram_channel_url`, `telegram_group_url`, `twitter_url`, `linkedin_url`, and `mailing_list_url`
- **Domain:** edit `CNAME` when changing the custom domain

### Logos and Other Images

- Session posters go in `assets/posters/`, named `session-<number>.<extension>`; set the exact relative path in that session's `poster` field. Omit the field when there is no poster.
- Sponsor logos go in `assets/sponsors/`; set the exact relative path in the session's sponsor `logo` field. PNG and SVG are supported, and logos can be omitted. The homepage sponsor wall is collected automatically from session sponsor records; there is no separate sponsor list to maintain.
- The site brand image is `assets/images/tehpug-logo.png`. Keep asset paths relative to the project root and don't reference files outside `assets/`.

### Page Layout and Behavior

Content-only changes should use the data files above. HTML structure lives in `templates/`; styles live in `assets/css/`; interactive archive behavior lives in `assets/js/`; generation and validation live in `build.py`. Change these only when a content edit cannot accomplish what you need.

## Validate and Submit Changes

Run `python3 build.py` from the project root. Then inspect the affected Persian and English pages under `dist/fa/` and `dist/en/`. The build checks session fields and numbering, and verifies that any configured poster or sponsor logo exists under `assets/`.

Commit the changes and open a Pull Request to `main`. Review the generated pages and GitHub Actions result; after the PR is merged, the workflow builds the site and deploys it to GitHub Pages.

---

## Free GitHub Pages + Custom Domain

For the default free GitHub Pages address, set **Settings → Pages → Build and deployment → Source** to **GitHub Actions**, leave **Custom domain** empty, and keep `CNAME` absent. For this repository, the site is available under `https://tehpug.github.io/tehpug.ir/` (with the Persian and English pages at `/fa/` and `/en/`).

To switch to `tehpug.ir`, add a `CNAME` file containing only `tehpug.ir`, set the same value under **Custom domain**, and point the domain's DNS to GitHub Pages (`A` records to `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, and `185.199.111.153`; optionally point `www` with a `CNAME` to `<org>.github.io`). If using Cloudflare DNS proxying, configure it for GitHub Pages or temporarily set these records to DNS-only while verifying the domain. Enable **Enforce HTTPS** after GitHub verifies the DNS records. With a custom domain enabled, GitHub Pages redirects the default `github.io` URL to the custom domain.
