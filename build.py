#!/usr/bin/env python3
"""
TehPUG Static Site Generator.

Reads `site.yaml`, `organizers.yaml`, and `sessions/*.md`, validates all session
frontmatter, renders Markdown content, and outputs a bilingual (fa & en) static
website into `dist/`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path
from typing import Any

import jinja2
import markdown
import yaml

ROOT = Path(__file__).resolve().parent
SESSIONS_DIR = ROOT / "sessions"
TEMPLATES_DIR = ROOT / "templates"
ASSETS_DIR = ROOT / "assets"
DIST_DIR = ROOT / "dist"

JALALI_MONTHS = [
    "",
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
]

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def gregorian_to_jalali(g_date: dt.date) -> tuple[int, int, int]:
    """Convert a Gregorian date to (jy, jm, jd) in the Jalali calendar."""
    gy, gm, gd = g_date.year, g_date.month, g_date.day
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def format_jalali(g_date: dt.date) -> str:
    jy, jm, jd = gregorian_to_jalali(g_date)
    return f"{jd} {JALALI_MONTHS[jm]} {jy}".translate(PERSIAN_DIGITS)


def parse_frontmatter_file(path: Path) -> dict[str, Any]:
    """Parse a Markdown file with YAML frontmatter."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path.name}: missing YAML frontmatter starting with '---'")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"{path.name}: malformed YAML frontmatter (missing closing '---')")
    data = yaml.safe_load(parts[1])
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: frontmatter must be a YAML mapping")
    return data


def validate_session(data: dict[str, Any], path: Path, md: markdown.Markdown, today: dt.date) -> dict[str, Any]:
    """Validate required fields on a session dict and enrich with rendered HTML."""
    required = ["number", "date", "time", "venue", "title", "content"]
    for key in required:
        if key not in data:
            raise ValueError(f"{path.name}: missing required field '{key}'")

    if not isinstance(data["number"], int):
        raise ValueError(f"{path.name}: 'number' must be an integer")

    raw_date = data["date"]
    if isinstance(raw_date, dt.date):
        date_obj = raw_date
    else:
        try:
            date_obj = dt.date.fromisoformat(str(raw_date))
        except ValueError as exc:
            raise ValueError(f"{path.name}: invalid ISO date '{raw_date}' (expected YYYY-MM-DD)") from exc

    for bilingual_key in ("venue", "title", "content"):
        val = data[bilingual_key]
        if not isinstance(val, dict) or "fa" not in val or "en" not in val:
            raise ValueError(f"{path.name}: '{bilingual_key}' must have both 'fa' and 'en' keys")

    sponsors = data.get("sponsors") or []
    if not isinstance(sponsors, list):
        raise ValueError(f"{path.name}: 'sponsors' must be a list")
    for idx, sp in enumerate(sponsors):
        if not isinstance(sp, dict) or "name" not in sp or "role" not in sp:
            raise ValueError(f"{path.name}: sponsor #{idx + 1} must have 'name' and 'role'")
        logo = sp.get("logo")
        if logo:
            if not isinstance(logo, str):
                raise ValueError(f"{path.name}: sponsor #{idx + 1} logo must be a path under assets/")
            logo_path = (ROOT / logo).resolve()
            if not logo_path.is_relative_to(ASSETS_DIR.resolve()) or not logo_path.is_file():
                raise ValueError(f"{path.name}: sponsor #{idx + 1} logo '{logo}' must be an existing file under assets/")

    poster = data.get("poster")
    if poster:
        if not isinstance(poster, str):
            raise ValueError(f"{path.name}: 'poster' must be a path under assets/")
        poster_path = (ROOT / poster).resolve()
        if not poster_path.is_relative_to(ASSETS_DIR.resolve()) or not poster_path.is_file():
            raise ValueError(f"{path.name}: poster '{poster}' must be an existing file under assets/")

    speakers = data.get("speakers") or []
    speakers_en = data.get("speakers_en") or []
    if not isinstance(speakers, list) or not all(isinstance(speaker, str) for speaker in speakers):
        raise ValueError(f"{path.name}: 'speakers' must be a list of names")
    if not isinstance(speakers_en, list) or not all(isinstance(speaker, str) for speaker in speakers_en):
        raise ValueError(f"{path.name}: 'speakers_en' must be a list of names")
    if speakers_en and len(speakers_en) != len(speakers):
        raise ValueError(f"{path.name}: 'speakers_en' must match the length of 'speakers'")

    display_num = data.get("display_number")
    if isinstance(display_num, dict):
        disp = {"fa": str(display_num.get("fa", data["number"])), "en": str(display_num.get("en", data["number"]))}
    else:
        s_num = str(display_num or data["number"])
        disp = {"fa": s_num, "en": s_num}

    md.reset()
    html_fa = md.convert(str(data["content"]["fa"]))
    md.reset()
    html_en = md.convert(str(data["content"]["en"]))

    track = str(data.get("track", "main"))
    track_label = data.get("track_label") or {
        "fa": "نشست اصلی" if track == "main" else track,
        "en": "Main Meetup" if track == "main" else track.title(),
    }

    return {
        "number": data["number"],
        "display_number": disp,
        "date": date_obj,
        "date_iso": date_obj.isoformat(),
        "date_formatted": {
            "fa": format_jalali(date_obj),
            "en": date_obj.strftime("%b %d, %Y"),
        },
        "time": str(data["time"]),
        "venue": data["venue"],
        "registration_url": data.get("registration_url", ""),
        "speakers": speakers,
        "speakers_en": speakers_en,
        "poster": poster or "",
        "slides_url": data.get("slides_url", ""),
        "sponsors": sponsors,
        "title": data["title"],
        "html_content": {"fa": html_fa, "en": html_en},
        "is_upcoming": date_obj >= today,
        "track": track,
        "track_label": track_label,
        "official": bool(data.get("official", track == "main")),
    }


def collect_unique_sponsors(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate sponsors across sessions for the Past Sponsors Wall."""
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for s in sessions:
        for sp in s["sponsors"]:
            key = (sp.get("url") or sp["name"]["en"]).strip().lower()
            if key and key not in seen:
                seen.add(key)
                unique.append(sp)
    return unique


def build(today: dt.date) -> None:
    site = yaml.safe_load((ROOT / "site.yaml").read_text(encoding="utf-8"))
    organizers = yaml.safe_load((ROOT / "organizers.yaml").read_text(encoding="utf-8"))
    events_data = yaml.safe_load((ROOT / "events.yaml").read_text(encoding="utf-8")) or {}
    events_list = events_data.get("events", [])

    md = markdown.Markdown(extensions=["fenced_code", "tables", "sane_lists", "nl2br"])

    sessions: list[dict[str, Any]] = []
    seen_numbers: set[int] = set()
    for path in sorted(SESSIONS_DIR.glob("*.md")):
        raw = parse_frontmatter_file(path)
        session = validate_session(raw, path, md, today)
        if session["number"] in seen_numbers:
            raise ValueError(f"Duplicate session number {session['number']} in {path.name}")
        seen_numbers.add(session["number"])
        sessions.append(session)

    upcoming = sorted([s for s in sessions if s["is_upcoming"]], key=lambda s: s["date"])
    past = sorted([s for s in sessions if not s["is_upcoming"]], key=lambda s: s["date"], reverse=True)
    all_ordered = upcoming + past

    next_session = upcoming[0] if upcoming else None
    recent_sessions = past[:6]
    past_sponsors = collect_unique_sponsors(past)
    unique_venues = {s["venue"]["en"].strip().lower() for s in sessions if s["venue"].get("en")}

    stats = {
        "total_sessions": sum(1 for s in past if s["official"]),
        "years_active": max(1, today.year - int(site.get("founded_year_gregorian", 2013))),
        "unique_hosts": len(unique_venues),
    }

    # Prepare clean dist/
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True)

    # Copy static assets and CNAME
    if ASSETS_DIR.exists():
        shutil.copytree(ASSETS_DIR, DIST_DIR / "assets")
    cname = ROOT / "CNAME"
    if cname.exists():
        shutil.copy2(cname, DIST_DIR / "CNAME")

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=jinja2.select_autoescape(["html", "xml"]),
    )

    # Root redirect dist/index.html
    (DIST_DIR / "index.html").write_text(
        env.get_template("root_redirect.html").render(),
        encoding="utf-8",
    )

    # Render bilingual routes
    for lang in ("fa", "en"):
        other = "en" if lang == "fa" else "fa"
        lang_dir = DIST_DIR / lang
        sessions_out = lang_dir / "sessions"
        sessions_out.mkdir(parents=True, exist_ok=True)

        # index.html
        (lang_dir / "index.html").write_text(
            env.get_template("index.html").render(
                lang=lang,
                site=site,
                page_title=site["site_name"][lang],
                root_prefix="../",
                lang_root="./",
                alt_url=f"../{other}/index.html",
                next_session=next_session,
                recent_sessions=recent_sessions,
                past_sponsors=past_sponsors,
                stats=stats,
            ),
            encoding="utf-8",
        )

        # archive.html
        (lang_dir / "archive.html").write_text(
            env.get_template("archive.html").render(
                lang=lang,
                site=site,
                page_title=site["archive"][lang]["title"],
                root_prefix="../",
                lang_root="./",
                alt_url=f"../{other}/archive.html",
                all_sessions=all_ordered,
            ),
            encoding="utf-8",
        )

        # organizers.html
        (lang_dir / "organizers.html").write_text(
            env.get_template("organizers.html").render(
                lang=lang,
                site=site,
                page_title=site["organizers_page"][lang]["title"],
                root_prefix="../",
                lang_root="./",
                alt_url=f"../{other}/organizers.html",
                organizers=organizers,
            ),
            encoding="utf-8",
        )

        # events.html
        (lang_dir / "events.html").write_text(
            env.get_template("events.html").render(
                lang=lang,
                site=site,
                page_title=site["events_page"][lang]["title"],
                root_prefix="../",
                lang_root="./",
                alt_url=f"../{other}/events.html",
                events=events_list,
            ),
            encoding="utf-8",
        )

        # mailing-list.html
        mailing_list_page = site["mailing_list_page"][lang]
        (lang_dir / "mailing-list.html").write_text(
            env.get_template("mailing_list.html").render(
                lang=lang,
                site=site,
                page_title=mailing_list_page["title"],
                root_prefix="../",
                lang_root="./",
                alt_url=f"../{other}/mailing-list.html",
                mailing_list_page=mailing_list_page,
            ),
            encoding="utf-8",
        )

        # Individual session pages
        session_tpl = env.get_template("session.html")
        for s in all_ordered:
            (sessions_out / f"{s['number']}.html").write_text(
                session_tpl.render(
                    lang=lang,
                    site=site,
                    page_title=f"#{s['display_number'][lang]} — {s['title'][lang]}",
                    root_prefix="../../",
                    lang_root="../",
                    alt_url=f"../../{other}/sessions/{s['number']}.html",
                    session=s,
                ),
                encoding="utf-8",
            )

    print(
        f"Built TehPUG site into {DIST_DIR}: "
        f"{len(upcoming)} upcoming, {len(past)} past sessions ({len(all_ordered)} total) in fa & en."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build TehPUG static website")
    parser.add_argument(
        "--today",
        help="Override current date (YYYY-MM-DD) for deterministic builds",
        default=None,
    )
    args = parser.parse_args()
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    build(today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
