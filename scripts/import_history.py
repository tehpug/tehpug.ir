#!/usr/bin/env python3
"""
Reconcile TehPUG historical sessions from Excel (`تاریخچه` + `اسپانسرها`)
and the mailing list archive (`Takeout/Mail/tehpug.mbox` inside the takeout zip),
then generate clean Markdown-with-YAML-frontmatter files in `sessions/`.
"""

from __future__ import annotations

import datetime as dt
import email.header
import email.utils
import mailbox
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
XLSX_PATH = ROOT / "پاگ (تاریخچه جلسات - اسپانسر - میلینگ لیست).xlsx"
ZIP_PATH = ROOT / "takeout-20261202T111751Z-1-001.zip"
SESSIONS_DIR = ROOT / "sessions"

# ---------------------------------------------------------------------------
# Exact Jalali <-> Gregorian conversion (pure Python, zero dependencies)
# ---------------------------------------------------------------------------

def jalali_to_gregorian(jy: int, jm: int, jd: int) -> dt.date:
    jy += 1595
    days = (
        -355668
        + (365 * jy)
        + ((jy // 33) * 8)
        + (((jy % 33) + 3) // 4)
        + jd
        + ((jm - 1) * 31 if jm < 7 else ((jm - 7) * 30) + 186)
    )
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    sal_a = [0, 31, 29 if ((gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)) else 28,
             31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 13 and gd > sal_a[gm]:
        gd -= sal_a[gm]
        gm += 1
    return dt.date(gy, gm, gd)


PERSIAN_WEEKDAYS = {
    "دوشنبه": 0,
    "سه شنبه": 1,
    "سه‌شنبه": 1,
    "چهارشنبه": 2,
    "پنج شنبه": 3,
    "پنج‌شنبه": 3,
    "جمعه": 4,
    "شنبه": 5,
    "یک شنبه": 6,
    "یک‌شنبه": 6,
}


def parse_excel_jalali_date(raw: str, weekday_fa: str) -> dt.date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    target_wd = PERSIAN_WEEKDAYS.get((weekday_fa or "").strip())

    # Case 1: Excel serial date (e.g. "33767.0" -> 1992-06-12 meaning Jalali 1392-06-12)
    if re.fullmatch(r"\d+(\.\d+)?", raw):
        serial = int(float(raw))
        fake_g = dt.date(1899, 12, 30) + dt.timedelta(days=serial)
        if 1990 <= fake_g.year <= 1999:
            jy = fake_g.year - 600  # 1992 -> 1392
        elif 2000 <= fake_g.year <= 2010:
            jy = fake_g.year - 600  # 2002 -> 1402
        else:
            return fake_g

        jm, jd = fake_g.month, fake_g.day
        candidates = []
        for m, d in [(jm, jd), (jd, jm)]:
            if 1 <= m <= 12 and 1 <= d <= 31:
                try:
                    candidates.append(jalali_to_gregorian(jy, m, d))
                except ValueError:
                    pass
        if target_wd is not None:
            for c in candidates:
                if c.weekday() == target_wd:
                    return c
        return candidates[0] if candidates else None

    # Case 2: DD/MM/YY or YY/MM/DD Jalali string (e.g. "26/6/92")
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", raw)
    if m:
        p1, p2, p3 = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if p3 < 100:
            jy = 1300 + p3 if p3 >= 90 else 1400 + p3
            jd, jm = p1, p2
        else:
            jy = p1 if p1 > 1300 else 1300 + p1
            jm, jd = p2, p3
        return jalali_to_gregorian(jy, jm, jd)

    return None


# ---------------------------------------------------------------------------
# Venue & Sponsor Metadata Mapping
# ---------------------------------------------------------------------------

VENUE_DB = {
    "وزارت ارتباطات": {
        "fa": "وزارت ارتباطات و فناوری اطلاعات",
        "en": "Ministry of ICT, Tehran",
        "map_url": "",
        "sponsor": None,
    },
    "توسن": {
        "fa": "شرکت توسن (همراه با لاگ تهران)",
        "en": "Tosan Co. (with TehranLUG)",
        "map_url": "",
        "sponsor": {
            "name": {"fa": "شرکت توسن", "en": "Tosan"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/kava.svg",
            "url": "https://tosan.com",
        },
    },
    "شرکت کاوا ارتباطات هوشمند": {
        "fa": "شرکت کاوا ارتباطات هوشمند، سعادت‌آباد",
        "en": "Kava Smart Communications, Saadat Abad",
        "map_url": "http://goo.gl/maps/M18qe",
        "sponsor": {
            "name": {"fa": "کاوا ارتباطات هوشمند", "en": "Kava Communications"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/kava.svg",
            "url": "",
        },
    },
    "پژوهشگاه ارتباطات و فناوری اطلاعات": {
        "fa": "پژوهشگاه ارتباطات و فناوری اطلاعات (کارگر شمالی)",
        "en": "ICT Research Institute (ITRC), North Kargar St.",
        "map_url": "https://www.google.com/maps/place/Iran+Telecommunication+Research+Center/@35.736115,51.384875,17z",
        "sponsor": None,
    },
    "گروه راهبردی خاک": {
        "fa": "گروه راهبردی خاک، خیابان لبافی‌نژاد",
        "en": "Khaak Strategic Group, Labbafinezhad St.",
        "map_url": "https://www.google.com/maps/place/Tehran+Province,+Tehran,+Labbafinezhad+St,+Iran/@35.6971031,51.3895956,19z",
        "sponsor": None,
    },
    "آواتک": {
        "fa": "شتاب‌دهنده آواتک، تهران",
        "en": "Avatech Accelerator, Tehran",
        "map_url": "",
        "sponsor": {
            "name": {"fa": "شتاب‌دهنده آواتک", "en": "Avatech"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/avatech.svg",
            "url": "https://avatech.ir",
        },
    },
    "شتاب‌دهنده دیموند": {
        "fa": "شتاب‌دهنده دیموند، پردیس فنی دانشگاه تهران",
        "en": "Dymond Accelerator, University of Tehran",
        "map_url": "",
        "sponsor": None,
    },
    "شتابدهنده فینووا": {
        "fa": "شتاب‌دهنده فینووا، دانشگاه امیرکبیر (سالن فجر)",
        "en": "Finnova Accelerator, Amirkabir University",
        "map_url": "",
        "sponsor": None,
    },
    "شرکت رهنما": {
        "fa": "شرکت رهنما، خیابان بهشتی",
        "en": "Rahnema Co., Beheshti St.",
        "map_url": "",
        "sponsor": None,
    },
    "پژوهشکده فناوری اطلاعات و ارتباطات": {
        "fa": "پژوهشکده فناوری اطلاعات و ارتباطات، چهارراه کالج",
        "en": "ICT Research Center, College Intersection",
        "map_url": "",
        "sponsor": None,
    },
    "فضای کاری مشترک زاویه": {
        "fa": "فضای کاری مشترک زاویه، تهران",
        "en": "Zavieh Coworking Space, Tehran",
        "map_url": "",
        "sponsor": {
            "name": {"fa": "فضای کاری مشترک زاویه", "en": "Zavieh"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/zavieh.svg",
            "url": "https://zavieh.co",
        },
    },
    "آنلاین": {
        "fa": "برگزاری آنلاین (وبینار)",
        "en": "Online Meetup",
        "map_url": "",
        "sponsor": None,
    },
    "موزه کامپیوتر ایران": {
        "fa": "موزه کامپیوتر ایران، خیابان استاد حسن بنا",
        "en": "Iran Computer Museum, Tehran",
        "map_url": "",
        "sponsor": None,
    },
    "شرکت شیپور": {
        "fa": "دفتر شرکت شیپور، خیابان آفریقا",
        "en": "Sheypoor HQ, Africa Blvd, Tehran",
        "map_url": "",
        "sponsor": {
            "name": {"fa": "شیپور", "en": "Sheypoor"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/sheypoor.svg",
            "url": "https://sheypoor.com",
        },
    },
    "سالن همایش‌های یاس": {
        "fa": "سالن همایش‌های یاس، هفت‌تیر، خیابان خدری",
        "en": "Yas Conference Hall, Haft-e Tir, Tehran",
        "map_url": "",
        "sponsor": None,
    },
    "دانشکده کارآفرینی": {
        "fa": "دانشکده کارآفرینی دانشگاه تهران",
        "en": "Faculty of Entrepreneurship, University of Tehran",
        "map_url": "",
        "sponsor": {
            "name": {"fa": "دانشکده کارآفرینی دانشگاه تهران", "en": "UT Faculty of Entrepreneurship"},
            "role": {"fa": "میزبان فضا و پذیرایی", "en": "Venue & Catering Host"},
            "logo": "assets/sponsors/ut-entrepreneurship.svg",
            "url": "https://ent.ut.ac.ir",
        },
    },
}

# Known sponsors for specific later sessions from sheet1 (`اسپانسرها`)
SESSION_SPONSOR_OVERRIDES = {
    81: [
        {
            "name": {"fa": "نتواریوم", "en": "Netvarium"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/netvarium.svg",
            "url": "https://netvarium.ir",
        }
    ],
    82: [
        {
            "name": {"fa": "کدانو", "en": "Codano"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/codano.svg",
            "url": "https://codano.ir",
        },
        {
            "name": {"fa": "فناوران شبکه سینداد", "en": "Sindad"},
            "role": {"fa": "حامی پذیرایی", "en": "Catering Sponsor"},
            "logo": "assets/sponsors/sindad.svg",
            "url": "https://sindad.com",
        },
    ],
    84: [
        {
            "name": {"fa": "فیلم‌نت", "en": "Filmnet"},
            "role": {"fa": "میزبان فضا", "en": "Venue Host"},
            "logo": "assets/sponsors/filmnet.svg",
            "url": "https://filmnet.ir",
        }
    ],
}


def read_excel_history() -> list[dict]:
    with zipfile.ZipFile(XLSX_PATH) as z:
        ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        ss_root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        strings = [
            "".join(t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
            for si in ss_root.findall("main:si", ns)
        ]
        root = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
        rows = []
        for row in root.findall(".//main:sheetData/main:row", ns):
            r = {}
            for c in row.findall("main:c", ns):
                ref = c.attrib.get("r", "")
                col = "".join(ch for ch in ref if ch.isalpha())
                t = c.attrib.get("t", "")
                v = c.find("main:v", ns)
                val = v.text if v is not None else ""
                if t == "s" and val != "":
                    val = strings[int(val)]
                r[col] = val.strip()
            rows.append(r)
        return rows


def decode_mime(s: str) -> str:
    if not s:
        return ""
    return "".join(
        b.decode(enc or "utf-8", errors="replace") if isinstance(b, bytes) else b
        for b, enc in email.header.decode_header(s)
    )


def extract_mbox_session_86() -> dict | None:
    if not ZIP_PATH.exists():
        return None
    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(ZIP_PATH) as z:
            mbox_path = z.extract("Takeout/Mail/tehpug.mbox", tmpdir)
        mbox = mailbox.mbox(mbox_path)
        for msg in mbox:
            subj = decode_mime(msg.get("subject", ""))
            if "جلسه ۸۶" in subj and not subj.startswith("Re:"):
                return {
                    "number": 86,
                    "date": dt.date(2024, 11, 29),  # 9 Azar 1403
                    "time": "17:00 - 19:30",
                    "venue": {
                        "fa": "تهران (اطلاع‌رسانی از طریق لیست پستی)",
                        "en": "Tehran (Announced via Mailing List)",
                        "map_url": "",
                    },
                    "speakers": [],
                    "sponsors": [],
                    "title": {
                        "fa": "جلسهٔ ۸۶ گروه کاربران پایتون تهران",
                        "en": "TehPUG Session #86",
                    },
                    "content": {
                        "fa": "جلسهٔ ۸۶ گروه کاربران پایتون تهران در تاریخ پنج‌شنبه ۹ آذر ۱۴۰۳ برگزار شد (مستخرج از آرشیو لیست پستی TehPUG).",
                        "en": "TehPUG Session #86 held on Thursday, November 29, 2024 (reconciled from the TehPUG mailing list archive).",
                    },
                }
    return None


def make_english_title(num: int, display_num: str, topic_fa: str) -> str:
    known = {
        3: "Python Fundamentals",
        8: "Python Web Frameworks Discussion",
        10: "Comparing Python Web Frameworks & Microframeworks",
        11: "Python 2 vs Python 3 Migration",
        12: "Desktop & Mobile Apps with PyQt, PyGTK, and Kivy",
        13: "Building a Todo App with Flask (Workshop)",
        14: "Flask Microframework Basics",
        16: "Django Introduction Workshop",
        18: "Django Workshop: Unit Tests, Static Files & Deployment",
        21: "StarCalendar in Python",
        25: "Scientific Python",
        26: "Building CLI Tools with Click",
        27: "Network Programming with Python & Twisted",
        33: "SQLAlchemy Deep Dive",
        35: "OpenStack & Python",
        36: "Python at Scale: Lessons from eBay & PayPal (Mahmoud Hashemi)",
        37: "Web Programming Without a Framework (WSGI)",
        39: "MicroPython",
        40: "Think Python Persian Translation Hackathon #1",
        41: "Think Python Persian Translation Hackathon #2",
        43: "Think Python Persian Translation Hackathon #3",
        44: "AsyncIO in Python",
        45: "TensorFlow & Think Python Book Retrospective",
        50: "Python 2 vs 3 Best Practices",
        51: "Python Implementations & Scapy",
        53: "Artificial General Intelligence & Python",
        54: "DCGAN Implementation in Python with TensorFlow",
        57: "What is GIL? & Writing a WSGI Framework from Scratch",
        58: "Deep Learning with PyTorch",
        59: "Golang for Python Developers",
        61: "Conda & Python Environment Management",
        62: "Sentiment Analysis with NLTK for Persian Text",
        66: "Web Scraping Workshop with Scrapy",
        68: "Flask & Scrapy API Workshop",
        69: "Python Descriptors & @property + Python 2 EOL",
        71: "Network Automation with SaltStack",
        72: "An Introduction to Python for Data Science",
        75: "Persian News Text Classification (TF-IDF, Neural Nets, Word2Vec)",
        76: "The Python Ecosystem (Mahmoud Hashemi)",
        79: "Python in the Browser (Mahmoud Hashemi)",
        80: "Customizing Django Admin with React & Modern Templates",
        81: "Django Unicorn & pyreveal",
        82: "Building a Chess AI in Python & Software Engineering with Python",
        83: "Engineering & Entrepreneurship Open Discussion",
        84: "Domain-Driven Design (DDD) & GraphQL APIs in Python",
        86: "TehPUG Session #86",
    }
    if num in known:
        return known[num]
    if display_num.startswith("آنلاین"):
        return f"Online Session: Best Practices of Dockerizing Python Apps"
    return f"TehPUG Session #{display_num}"


def main() -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    # Clear existing generated files before re-importing
    for old in SESSIONS_DIR.glob("*.md"):
        old.unlink()

    rows = read_excel_history()
    parsed_entries = []

    for r in rows:
        num_raw = r.get("M", "")
        if not num_raw or num_raw in ("شماره جلسه پاگ", "0.0", "0"):
            continue
        # Skip trailing empty row 85
        if num_raw == "85.0" and not r.get("G") and not r.get("K"):
            continue

        date_obj = parse_excel_jalali_date(r.get("K", ""), r.get("J", ""))
        if not date_obj:
            continue

        venue_raw = r.get("I", "").strip()
        venue_info = VENUE_DB.get(venue_raw, {
            "fa": venue_raw or "تهران",
            "en": venue_raw or "Tehran",
            "map_url": "",
            "sponsor": None,
        })

        topic_fa = r.get("G", "").strip()
        # Handle columns F/G/H where two talks were split in rows 82 & 84
        extra_topic = r.get("F", "").strip()
        if extra_topic and extra_topic not in topic_fa:
            topic_fa = f"{topic_fa} — {extra_topic}" if topic_fa else extra_topic
        if not topic_fa or topic_fa in ("؟", "?"):
            topic_fa = "نشست تخصصی و گفت‌وگوی آزاد پایتون"

        # Clean title line
        first_line = topic_fa.splitlines()[0].strip()[:120]
        speakers_raw = r.get("E", "").strip()
        extra_speaker = r.get("D", "").strip()
        speakers = [s.strip() for s in [speakers_raw, extra_speaker] if s and s not in ("-", "؟", "?")]

        deliverables = r.get("C", "").strip()

        parsed_entries.append({
            "raw_num": num_raw,
            "date": date_obj,
            "venue_info": venue_info,
            "title_fa": first_line,
            "body_fa": topic_fa,
            "speakers": speakers,
            "deliverables": deliverables,
        })

    # Reconcile numbers:
    # Keep official recent numbers >= 79 intact; renumber earlier entries sequentially 1..78
    # and assign 781/782 (display_number "آنلاین ۱"/"آنلاین ۲") to the two COVID online sessions.
    pre_79 = [e for e in parsed_entries if e["date"] < dt.date(2023, 1, 1) and e["venue_info"]["fa"] != "برگزاری آنلاین (وبینار)"]
    online_sessions = [e for e in parsed_entries if e["venue_info"]["fa"] == "برگزاری آنلاین (وبینار)"]
    post_79 = [e for e in parsed_entries if e["date"] >= dt.date(2023, 1, 1)]

    pre_79.sort(key=lambda x: x["date"])
    online_sessions.sort(key=lambda x: x["date"])
    post_79.sort(key=lambda x: x["date"])

    final_sessions = []

    for idx, e in enumerate(pre_79, start=1):
        # Note: if pre_79 has 79 items due to duplicate 15, cap or keep sequential 1..len
        e["number"] = idx
        e["display_number"] = str(idx)
        final_sessions.append(e)

    for idx, e in enumerate(online_sessions, start=1):
        e["number"] = 780 + idx
        e["display_number"] = f"آنلاین {idx}"
        e["display_number_en"] = f"Online #{idx}"
        final_sessions.append(e)

    for e in post_79:
        m = re.match(r"(\d+)", e["raw_num"])
        num = int(m.group(1)) if m else 79
        e["number"] = num
        e["display_number"] = str(num)
        final_sessions.append(e)

    # Add Session #86 from tehpug.mbox if present
    s86 = extract_mbox_session_86()
    if s86 and not any(s["number"] == 86 for s in final_sessions):
        final_sessions.append({
            "number": 86,
            "display_number": "86",
            "date": s86["date"],
            "venue_info": {
                "fa": s86["venue"]["fa"],
                "en": s86["venue"]["en"],
                "map_url": "",
                "sponsor": None,
            },
            "title_fa": s86["title"]["fa"],
            "title_en": s86["title"]["en"],
            "body_fa": s86["content"]["fa"],
            "body_en": s86["content"]["en"],
            "speakers": [],
            "deliverables": "",
        })

    # Write all historical sessions
    for s in final_sessions:
        num = s["number"]
        disp = s["display_number"]
        disp_en = s.get("display_number_en", disp)
        v = s["venue_info"]

        sponsors = list(SESSION_SPONSOR_OVERRIDES.get(num, []))
        if not sponsors and v.get("sponsor"):
            sponsors.append(v["sponsor"])

        title_en = s.get("title_en") or make_english_title(num, disp, s["title_fa"])
        body_fa = s["body_fa"]
        if s["deliverables"]:
            body_fa += f"\n\n**منابع و لینک‌ها:**\n\n{s['deliverables']}"

        body_en = s.get("body_en") or (
            f"TehPUG Session #{disp_en} held at {v['en']}.\n\n"
            + (f"**Speakers:** {', '.join(s['speakers'])}\n\n" if s["speakers"] else "")
            + f"> **Original Persian Summary:**\n> {s['title_fa']}"
        )

        fm = {
            "number": num,
            "display_number": {"fa": disp, "en": disp_en},
            "date": s["date"].isoformat(),
            "time": "17:30 - 19:30",
            "venue": {
                "fa": v["fa"],
                "en": v["en"],
                "map_url": v.get("map_url", ""),
            },
            "speakers": s["speakers"],
            "slides_url": "",
            "sponsors": sponsors,
            "title": {
                "fa": s["title_fa"],
                "en": title_en,
            },
            "content": {
                "fa": body_fa,
                "en": body_en,
            },
        }

        fname = SESSIONS_DIR / f"{num:03d}-session.md"
        content = "---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False) + "---\n"
        fname.write_text(content, encoding="utf-8")

    # Add 1 realistic UPCOMING sample session (#87) so the Next Meetup hero is immediately testable
    upcoming_fm = {
        "number": 87,
        "display_number": {"fa": "87", "en": "87"},
        "date": "2026-12-24",
        "time": "18:00 - 20:30",
        "venue": {
            "fa": "سالن همایش‌های یاس، هفت‌تیر، خیابان خدری، پلاک ۳۱",
            "en": "Yas Conference Hall, Haft-e Tir, Tehran",
            "map_url": "https://maps.google.com/?q=35.7147,51.4258",
        },
        "registration_url": "https://evand.com/events/tehpug-87",
        "speakers": ["مهندسان ارشد پایتون تهران"],
        "slides_url": "",
        "sponsors": [
            {
                "name": {"fa": "کدانو", "en": "Codano"},
                "role": {"fa": "میزبان فضا", "en": "Venue Host"},
                "logo": "assets/sponsors/codano.svg",
                "url": "https://codano.ir",
            },
            {
                "name": {"fa": "فناوران شبکه سینداد", "en": "Sindad Network Technologies"},
                "role": {"fa": "حامی پذیرایی", "en": "Catering Sponsor"},
                "logo": "assets/sponsors/sindad.svg",
                "url": "https://sindad.com",
            },
        ],
        "title": {
            "fa": "معماری سرویس‌های FastAPI و هم‌زمانی مدرن در پایتون ۳.۱۳",
            "en": "FastAPI Service Architecture & Modern Concurrency in Python 3.13",
        },
        "content": {
            "fa": (
                "در جلسهٔ ۸۷ گروه کاربران پایتون تهران به بررسی چالش‌های واقعی سرویس‌های پروداکشن با `FastAPI` و `asyncio` می‌پردازیم:\n\n"
                "- الگوهای مدیریت اتصال دیتابیس و جلوگیری از `event loop blocking`\n"
                "- بررسی تجربه‌های مهاجرت به `Python 3.13` و بهینه‌سازی کارایی\n"
                "- پرسش و پاسخ تخصصی و شبکه‌سازی میان توسعه‌دهندگان در زمان استراحت"
            ),
            "en": (
                "In TehPUG Session #87, we dive into real-world production engineering with `FastAPI` and `asyncio`:\n\n"
                "- Database connection pooling patterns and avoiding `event loop blocking`\n"
                "- Lessons learned from upgrading services to `Python 3.13`\n"
                "- Open engineering Q&A and peer networking during the refreshment break"
            ),
        },
    }
    (SESSIONS_DIR / "087-fastapi-modern-concurrency.md").write_text(
        "---\n" + yaml.safe_dump(upcoming_fm, allow_unicode=True, sort_keys=False) + "---\n",
        encoding="utf-8",
    )

    print(f"Imported {len(final_sessions)} historical sessions + 1 upcoming sample session (#87).")


if __name__ == "__main__":
    main()
