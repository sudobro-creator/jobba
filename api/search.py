"""
Jobba's job-finding agent, running as a Vercel Function at /api/search.

The website calls it once for each source, so results appear as each one answers:
  /api/search?source=himalayas&q=accountant&location=Lagos&mode=remote,contract&days=7

Settings (Vercel > your project > Settings > Environment Variables):
  JSEARCH_API_KEY   turns on LinkedIn, Indeed, Glassdoor and others
  DEFAULT_COUNTRY   two-letter country used by JSearch when a visitor gives none (default: ng)
"""
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler

JSEARCH_PAGES = 1    # each page = 1 request from your JSearch allowance, up to 10 jobs
MAX_JOBS = 200       # per source
HOUR = 3600

TYPES = {"full-time": "Full-time", "part-time": "Part-time", "contract": "Contract", "internship": "Internship"}
MODES = {"remote", "onsite", *TYPES}

# name: (two-letter code, other names, regions that include it)
COUNTRIES = {
    "nigeria": ("ng", [], ["africa", "emea"]),
    "ghana": ("gh", [], ["africa", "emea"]),
    "kenya": ("ke", [], ["africa", "emea"]),
    "south africa": ("za", [], ["africa", "emea"]),
    "egypt": ("eg", [], ["africa", "emea"]),
    "rwanda": ("rw", [], ["africa", "emea"]),
    "uganda": ("ug", [], ["africa", "emea"]),
    "united kingdom": ("gb", ["uk", "england", "scotland", "wales"], ["europe", "emea"]),
    "ireland": ("ie", [], ["europe", "emea"]),
    "germany": ("de", ["deutschland"], ["europe", "emea"]),
    "france": ("fr", [], ["europe", "emea"]),
    "netherlands": ("nl", [], ["europe", "emea"]),
    "spain": ("es", [], ["europe", "emea"]),
    "italy": ("it", [], ["europe", "emea"]),
    "portugal": ("pt", [], ["europe", "emea"]),
    "poland": ("pl", [], ["europe", "emea"]),
    "united states": ("us", ["usa", "us", "america"], ["north america"]),
    "canada": ("ca", [], ["north america"]),
    "united arab emirates": ("ae", ["uae", "dubai"], ["emea", "middle east"]),
    "saudi arabia": ("sa", [], ["emea", "middle east"]),
    "india": ("in", [], ["asia", "apac"]),
    "singapore": ("sg", [], ["asia", "apac"]),
    "australia": ("au", [], ["apac", "oceania"]),
}
ANYWHERE = ["worldwide", "anywhere", "global"]
CITIES = {
    "lagos": "nigeria", "abuja": "nigeria", "ibadan": "nigeria", "port harcourt": "nigeria", "kano": "nigeria",
    "enugu": "nigeria", "benin city": "nigeria", "kaduna": "nigeria", "abeokuta": "nigeria", "ikeja": "nigeria",
    "accra": "ghana", "kumasi": "ghana", "nairobi": "kenya", "mombasa": "kenya", "kigali": "rwanda",
    "kampala": "uganda", "cairo": "egypt", "johannesburg": "south africa", "cape town": "south africa",
    "durban": "south africa", "london": "united kingdom", "manchester": "united kingdom", "dublin": "ireland",
    "berlin": "germany", "munich": "germany", "hamburg": "germany", "paris": "france", "amsterdam": "netherlands",
    "madrid": "spain", "barcelona": "spain", "lisbon": "portugal", "new york": "united states",
    "toronto": "canada", "abu dhabi": "united arab emirates", "riyadh": "saudi arabia",
    "bangalore": "india", "mumbai": "india", "sydney": "australia",
}


def get_json(url, params=None, headers=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        "User-Agent": "Jobba/1.0",
        "Accept": "application/json",
        **(headers or {}),
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def has_words(needle, text):
    """True if needle appears in text as whole words ('us' won't match 'Austria')."""
    return re.search(r"(?<!\w)" + re.escape(needle.lower()) + r"(?!\w)", text.lower()) is not None


def parse_time(value):
    """Turn a Unix timestamp or ISO date into a UTC datetime, or None."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            if value > 1e11:  # milliseconds
                value /= 1000
            return datetime.fromtimestamp(value, timezone.utc)
        moment = datetime.fromisoformat(re.sub(r"\.\d+", "", str(value)).replace("Z", "+00:00"))
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def job_types(values):
    """Normalise labels such as 'FULLTIME', 'Full Time', 'Contractor'."""
    found = []
    for value in values or []:
        v = re.sub(r"[^a-z]", "", str(value).lower())
        for key, label in (("fulltime", "Full-time"), ("parttime", "Part-time"),
                           ("contract", "Contract"), ("freelance", "Contract"),
                           ("temporary", "Contract"), ("intern", "Internship")):
            if key in v and label not in found:
                found.append(label)
    return found


def country_info(location):
    """Find the country in 'Lagos, Nigeria' -> ('nigeria', details)."""
    for part in reversed([p.strip().lower() for p in location.split(",") if p.strip()]):
        for name, info in COUNTRIES.items():
            if part == name or part == info[0] or part in info[1]:
                return name, info
    return None, None


def with_country(location):
    """'Lagos' -> 'Lagos, nigeria', so a city alone still finds its country."""
    if location and not country_info(location)[0]:
        for part in location.lower().split(","):
            if part.strip() in CITIES:
                return f"{location}, {CITIES[part.strip()]}"
    return location


def make_job(source, title, company, location, remote, types, posted, url):
    def clean(text):
        return re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip()
    return {
        "source": source,
        "title": clean(title) or "Untitled job",
        "company": clean(company),
        "location": clean(location) or ("Worldwide" if remote else ""),
        "remote": bool(remote),
        "types": job_types(types),
        "posted": parse_time(posted),
        "url": url if str(url or "").startswith(("http://", "https://")) else "",
    }


def location_matches(job, wanted):
    if not wanted:
        return True
    text = job["location"]
    parts = [p.strip() for p in wanted.split(",") if p.strip()]
    if not parts:
        return True
    if not job["remote"]:  # an on-site job must be in the place asked for
        name, info = country_info(parts[0])
        return any(has_words(n, text) for n in [parts[0]] + ([name] + info[1] if name else []))
    name, info = country_info(wanted)
    accepted = parts + ANYWHERE + ([name] + info[1] + info[2] if name else [])
    return any(has_words(a, text) for a in accepted)


def shorten(places, wanted):
    """'Nigeria and 40 more' instead of a list of 41 countries."""
    if len(places) <= 3:
        return ", ".join(places)
    name, _ = country_info(wanted)
    first = next((p for p in places if name and p.lower() == name), places[0])
    return f"{first} and {len(places) - 1} more"


# ---------- sources ----------

def from_himalayas(s):
    params = {"sort": "recent"}
    if s["q"]:
        params["q"] = s["q"]
    name, _ = country_info(s["location"])
    if name:
        params["country"] = name
    jobs = []
    for page in range(1, 4):
        batch = get_json("https://himalayas.app/jobs/api/search", {**params, "page": page}).get("jobs") or []
        if not batch:
            break
        for j in batch:
            places = [str(p) for p in j.get("locationRestrictions") or []]
            job = make_job("Himalayas", j.get("title"), j.get("companyName"), ", ".join(places), True,
                           [j.get("employmentType")], j.get("pubDate"), j.get("applicationLink"))
            if name or location_matches(job, s["location"]):
                if places:
                    job["location"] = shorten(places, s["location"])
                jobs.append(job)
    return jobs


def from_jobicy(s):
    params = {"count": 100}
    if len(s["q"]) >= 2:
        params["tag"] = s["q"]
    data = get_json("https://jobicy.com/api/jobs", params)
    jobs = [make_job("Jobicy", j.get("jobTitle"), j.get("companyName"), j.get("jobGeo"), True,
                     j.get("jobType"), j.get("pubDate"), j.get("url")) for j in data.get("jobs") or []]
    return [j for j in jobs if location_matches(j, s["location"])]


def from_arbeitnow(s):
    words = s["q"].split()
    jobs = []
    for page in (1, 2):
        for j in get_json("https://www.arbeitnow.com/api/job-board-api", {"page": page}).get("data") or []:
            text = " ".join([j.get("title") or "", *(j.get("tags") or [])])
            if all(has_words(w, text) for w in words):
                jobs.append(make_job("Arbeitnow", j.get("title"), j.get("company_name"), j.get("location"),
                                     j.get("remote"), j.get("job_types"), j.get("created_at"), j.get("url")))
    return [j for j in jobs if location_matches(j, s["location"])]


def from_jsearch(s):
    _, info = country_info(s["location"])
    params = {
        "query": s["q"] + (" in " + s["location"] if s["location"] else ""),
        "num_pages": JSEARCH_PAGES,
        "country": info[0] if info else os.environ.get("DEFAULT_COUNTRY", "").strip().lower() or "ng",
    }
    if s["days"]:
        params["date_posted"] = next((name for limit, name in ((1, "today"), (3, "3days"), (7, "week"), (31, "month"))
                                      if s["days"] <= limit), "all")
    if "remote" in s["modes"] and "onsite" not in s["modes"]:
        params["work_from_home"] = "true"
    codes = {"full-time": "FULLTIME", "part-time": "PARTTIME", "contract": "CONTRACTOR", "internship": "INTERN"}
    chosen = [codes[m] for m in codes if m in s["modes"]]
    if chosen:
        params["employment_types"] = ",".join(chosen)
    data = get_json("https://api.openwebninja.com/jsearch/search-v2", params,
                    {"x-api-key": os.environ["JSEARCH_API_KEY"].strip()}).get("data")
    if isinstance(data, dict):
        data = data.get("jobs") or next((v for v in data.values() if isinstance(v, list)), [])
    jobs = []
    for j in data or []:
        place = j.get("job_location") or ", ".join(
            p for p in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if p)
        jobs.append(make_job(j.get("job_publisher") or "Google for Jobs", j.get("job_title"), j.get("employer_name"),
                             place, j.get("job_is_remote"),
                             j.get("job_employment_types") or [j.get("job_employment_type")],
                             j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
                             j.get("job_apply_link")))
    return jobs


SOURCES = {"himalayas": from_himalayas, "jobicy": from_jobicy, "arbeitnow": from_arbeitnow, "jsearch": from_jsearch}


# ---------- request handling ----------

def keep(job, s, now):
    places = s["modes"] & {"remote", "onsite"}
    if places and ("remote" if job["remote"] else "onsite") not in places:
        return False
    types = {TYPES[m] for m in s["modes"] if m in TYPES}
    if types and not types & set(job["types"]):
        return False
    return not s["days"] or bool(job["posted"] and job["posted"] >= now - timedelta(days=s["days"]))


def answer(query):
    """Returns (HTTP status, body, seconds the result may be cached)."""
    def get(name, limit):
        return re.sub(r"\s+", " ", query.get(name, [""])[0]).strip()[:limit]

    source = get("source", 20)
    if source not in SOURCES:
        return 400, {"error": "Unknown source"}, 0
    days = get("days", 3)
    s = {
        "q": get("q", 80),
        "location": with_country(get("location", 80)),
        "modes": MODES & set(get("mode", 80).lower().split(",")),
        "days": int(days) if re.fullmatch(r"[0-9]+", days) else 0,
    }
    if source == "jsearch":
        if not os.environ.get("JSEARCH_API_KEY", "").strip():
            return 200, {"state": "off", "jobs": []}, 0
        if not s["q"]:  # a blank search would spend your allowance on random jobs
            return 200, {"state": "needs_title", "jobs": []}, 0
    try:
        found = SOURCES[source](s)
    except urllib.error.HTTPError as error:
        print(f"{source}: HTTP {error.code}")  # visible in Vercel's logs
        state = "busy" if error.code == 429 else "failed"
        return 200, {"state": state, "jobs": []}, 300 if state == "busy" else 0
    except Exception as error:
        print(f"{source}: {type(error).__name__}: {error}")
        return 200, {"state": "failed", "jobs": []}, 0
    now = datetime.now(timezone.utc)
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    jobs = sorted((j for j in found if keep(j, s, now)), key=lambda j: j["posted"] or oldest, reverse=True)[:MAX_JOBS]
    for job in jobs:
        job["posted"] = job["posted"].isoformat() if job["posted"] else None
    # JSearch results are kept longer because each fresh search costs a request
    return 200, {"state": "ok", "jobs": jobs}, 6 * HOUR if source == "jsearch" else HOUR


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body, cache = answer(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        # max-age=0 keeps browsers fresh; s-maxage lets Vercel reuse the answer for everyone
        self.send_header("Cache-Control", f"public, max-age=0, s-maxage={cache}" if cache else "no-store")
        self.end_headers()
        self.wfile.write(data)
