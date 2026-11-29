"""Build the Alondra1 landing page into static folders, one per environment.

Standard library only. Content data lives in config/site.json; each environment (dev, prod) overlays its site URL,
links, analytics and indexing rules. One image carries both variants and nginx serves the one named by
ALONDRA1_ENVIRONMENT, so prod runs exactly the image that passed in dev. Environment variables (SITE_URL, LOGIN_URL,
REGISTER_URL, PRIVACY_URL, TERMS_URL, CONTACT_URL, GTM_ID) still override values for local builds.

    python build.py                    # -> dist/dev and dist/prod
    python build.py --env prod         # -> dist/ (one variant)
    python build.py --out /dist        # Docker build stage
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "site.json"
LEGAL = ROOT / "config" / "legal.json"
USE_CASES = ROOT / "config" / "use-cases.json"
SCREENSHOTS = ROOT / "config" / "screenshots.json"
LEGAL_DIR = ROOT / "src" / "legal"
# slug -> (page title, meta description). Each is built to /<slug>/index.html from src/legal/<slug>.html.
LEGAL_PAGES = {
    "privacy": ("Privacy policy", "What personal data Alondra1 processes, why, where, for how long, and your rights."),
    "terms": ("Terms of use", "The terms for using the Alondra1 apps, website and cloud."),
    "contact": ("Contact", "How to reach Alondra1, and the legal notice."),
}
LEGAL_FIELDS = ("operatorName", "operatorAddress", "contactEmail", "privacyEmail", "representative", "registerEntry",
                "vatId", "supervisoryAuthority", "governingLaw", "emailProvider", "effectiveDate")
PLACEHOLDER = re.compile(r"\[[A-Z][^\]]*\]")
TEMPLATE = ROOT / "src" / "index.html"
DOWNLOADS_TEMPLATE = ROOT / "src" / "downloads.html"
PARTIALS = ROOT / "src" / "partials"
STATIC = ROOT / "src"  # styles.css, main.js
PUBLIC = ROOT / "public"  # copied as-is

CORE_FREE_APPS = ("To-do", "Mail", "Calendar", "Notes", "Contacts")
PAID_ONLY_FEATURES = ("Cloud sync", "Archive")
PLATFORM_IDS = ("windows", "macos", "android", "ios", "tablet", "web")
ENVIRONMENTS = ("dev", "prod")
# Mail and Contacts exist only in the Windows app; no other platform may claim them (spec v1.1 section 9).
WINDOWS_ONLY_MODULES = ("Mail", "Contacts")
PLATFORM_STATUSES = ("available", "comingSoon", "notSupported")
# The Downloads page (Landing V4 §3.1) shows the three supported platforms, each with its own anchor (#windows, ...).
DOWNLOAD_PLATFORMS = ("windows", "web", "android")
LINK_ENV = {
    "login": "LOGIN_URL",
    "register": "REGISTER_URL",
    "privacy": "PRIVACY_URL",
    "terms": "TERMS_URL",
    "contact": "CONTACT_URL",
    "account": "ACCOUNT_URL",  # account management (devices, deletion); sign-in itself is "login"
}


class ConfigError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------------------------

def load_config(path: Path = CONFIG, env: dict[str, str] | None = None, environment: str | None = None) -> dict:
    env = os.environ if env is None else env
    config = json.loads(path.read_text(encoding="utf-8"))
    config.pop("$comment", None)
    environments = config.pop("environments", {})
    config["environment"] = environment or "local"
    config["noindex"] = False
    config["webAppUrl"] = ""
    config["feedbackUrl"] = ""
    gtm_default = ""
    if environment is not None:
        if environment not in ENVIRONMENTS or environment not in environments:
            raise ConfigError(f"unknown environment {environment!r}")
        overlay = environments[environment]
        config["siteUrl"] = overlay["siteUrl"]
        config["links"] = dict(overlay["links"])
        config["noindex"] = bool(overlay["noindex"])
        config["webAppUrl"] = overlay.get("webAppUrl", "")
        # Where testers report problems and ideas (dev: the public GitHub issues of this repository).
        config["feedbackUrl"] = overlay.get("feedbackUrl", "")
        gtm_default = overlay.get("gtmId", "")
        # Per-environment facts: the Web app button and platform availability (a download verified on dev is not
        # thereby available in prod).
        if "webApp" in overlay:
            config["webApp"] = {**config.get("webApp", {}), **overlay["webApp"]}
        if "demo" in overlay:
            config["demo"] = {**config.get("demo", {}), **overlay["demo"]}
        for platform in config["platforms"]:
            change = overlay.get("platforms", {}).get(platform["id"])
            if change:
                unknown = set(change) - {"status", "downloadUrl", "subtitle", "note", "channel", "checksumUrl", "releaseUrl"}
                if unknown:
                    raise ConfigError(f"environments.{environment}.platforms.{platform['id']}: unknown fields {sorted(unknown)}")
                platform.update(change)
    if env.get("SITE_URL"):
        config["siteUrl"] = env["SITE_URL"]
    for key, var in LINK_ENV.items():
        if env.get(var) is not None and env.get(var) != "":
            config["links"][key] = env[var].strip()
    # Google Tag Manager: from the environment (prod only) or GTM_ID; never in a noindex (dev) variant.
    config["gtmId"] = (env.get("GTM_ID") or gtm_default).strip()
    if config["noindex"]:
        config["gtmId"] = ""
    config["useCases"] = load_use_cases()
    config["screenshots"] = load_screenshots()
    validate(config)
    return config


# Landing V4 §5.2: exactly these scenarios, in this order; no finance, startup or work examples.
USE_CASE_IDS = ("shopping", "travel", "study", "my-day", "home", "family", "celebrations", "fitness", "home-improvement",
                "meal-planning", "personal-goals", "pet-care", "moving-home", "hobbies")
ONE_DONE = ("study", "family", "pet-care")
ACCENTS = ("mint", "sky", "lavender", "butter", "peach", "rose", "lilac")
FORBIDDEN_TOPICS = re.compile(r"\b(financ\w*|budget\w*|invest\w*|startup\w*|business|corporate|client\w*|invoice\w*|work)\b", re.I)


def load_use_cases(path: Path | None = None) -> list[dict]:
    data = json.loads((path or USE_CASES).read_text(encoding="utf-8"))
    cases = data["useCases"]
    if tuple(c.get("id") for c in cases) != USE_CASE_IDS:
        raise ConfigError(f"use cases must be exactly {list(USE_CASE_IDS)} in this order")
    task_ids = set()
    for case in cases:
        for key in ("label", "icon", "accent", "headline", "description", "listTitle"):
            if not isinstance(case.get(key), str) or not case[key].strip():
                raise ConfigError(f"use case {case['id']!r}: {key} is required")
        if case["icon"] not in ICONS:
            raise ConfigError(f"use case {case['id']!r}: unknown icon {case['icon']!r}")
        if case["accent"] not in ACCENTS:
            raise ConfigError(f"use case {case['id']!r}: accent must be one of {list(ACCENTS)}")
        tasks = case.get("tasks", [])
        if len(tasks) != 5:
            raise ConfigError(f"use case {case['id']!r} needs exactly five tasks")
        done = 1 if case["id"] in ONE_DONE else 2
        if [t.get("completed") for t in tasks] != [i < done for i in range(5)]:
            raise ConfigError(f"use case {case['id']!r}: the first {done} task(s) start completed, the rest open")
        for task in tasks:
            if not re.fullmatch(r"[a-z0-9-]+", task.get("id", "")) or task["id"] in task_ids:
                raise ConfigError(f"use case {case['id']!r}: task ids must be unique slugs")
            task_ids.add(task["id"])
        text = " ".join([case["label"], case["headline"], case["description"], case["listTitle"]] + [t["title"] for t in tasks])
        if FORBIDDEN_TOPICS.search(text):
            raise ConfigError(f"use case {case['id']!r}: personal use only (no finance, business or work)")
    return cases


def load_screenshots(path: Path | None = None) -> dict:
    data = json.loads((path or SCREENSHOTS).read_text(encoding="utf-8"))["screenshots"]
    for pid, shot in data.items():
        if pid not in DOWNLOAD_PLATFORMS:
            raise ConfigError(f"screenshots: {pid!r} is not a shown platform")
        for key in ("files", "width", "height", "alt", "app", "build", "captured", "fixture", "viewport"):
            if not shot.get(key):
                raise ConfigError(f"screenshots.{pid}: {key} is required (asset manifest, Landing V4 §4.2)")
        for name in list(shot["files"].values()) + list(shot.get("webp", {}).values()):
            if not (PUBLIC / "images" / name).is_file():
                raise ConfigError(f"screenshots.{pid}: missing public/images/{name}")
    return data


def is_external_url(value: str) -> bool:
    return value.startswith("https://") or value.startswith("mailto:")


def is_valid_link(value: str) -> bool:
    """A link may be an https/mailto URL, a site path, or an on-page anchor. Plain http is refused."""
    return is_external_url(value) or value.startswith("/") or bool(re.fullmatch(r"#[a-z][a-z0-9-]*", value))


def validate(config: dict) -> None:
    feedback = config.get("feedbackUrl", "")
    if feedback and not feedback.startswith("https://"):
        raise ConfigError(f"feedbackUrl must be an https URL, got {feedback!r}")
    site = config.get("siteUrl", "")
    if not re.fullmatch(r"https://[a-z0-9.-]+", site):
        raise ConfigError(f"siteUrl must be an https origin without a trailing slash, got {site!r}")

    for key, value in config["links"].items():
        if key not in LINK_ENV:
            raise ConfigError(f"unknown link {key!r}")
        if value and not is_valid_link(value):
            raise ConfigError(f"links.{key} must be https://, mailto:, /path or #anchor, got {value!r}")

    environment = config.get("environment", "local")
    web = config.get("webApp", {"enabled": False})
    if web.get("enabled") and environment != "local" and not config.get("webAppUrl", "").startswith("https://"):
        raise ConfigError("webApp.enabled needs an https webAppUrl for the environment")
    demo = config.get("demo", {"enabled": False})
    if demo.get("enabled"):
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", demo.get("path", "")):
            raise ConfigError("demo.path must be a plain path segment (no scheme, host or query: never an open redirect)")
        if environment != "local" and not config.get("webAppUrl", "").startswith("https://"):
            raise ConfigError("demo.enabled needs an https webAppUrl for the environment")
    if environment == "dev" and not config["siteUrl"].endswith("alondra1.dev"):
        raise ConfigError("the dev variant must use a dev hostname")
    def is_dev_name(value: str) -> bool:
        return "alondra1.dev" in value or "dev.alondra1.com" in value  # dev zone, and the former dev names

    if environment == "prod" and (
            is_dev_name(config["siteUrl"]) or is_dev_name(config.get("webAppUrl", ""))
            or any(is_dev_name(value) for value in config["links"].values())):
        raise ConfigError("the prod variant must not contain a dev hostname")
    if config.get("gtmId") and not re.fullmatch(r"GTM-[A-Z0-9]{4,12}", config["gtmId"]):
        raise ConfigError(f"GTM_ID must look like GTM-XXXXXXX, got {config['gtmId']!r}")

    plans = config["plans"]
    fields = {"id", "name", "priceLabel", "periodLabel", "description", "features", "ctaLabel", "ctaUrl",
              "featured", "enabled"}
    ids = [p.get("id") for p in plans]
    if len(set(ids)) != len(ids):
        raise ConfigError("plan ids must be unique")
    for plan in plans:
        missing = fields - plan.keys()
        if missing:
            raise ConfigError(f"plan {plan.get('id')!r} misses {sorted(missing)}")
        if plan["enabled"] and not (plan["ctaUrl"] and is_valid_link(plan["ctaUrl"])):
            raise ConfigError(f"plan {plan['id']!r} is enabled but has no valid ctaUrl")
    free = next((p for p in plans if p["id"] == "free"), None)
    if free is None:
        raise ConfigError("a 'free' plan is required")
    for app in CORE_FREE_APPS:
        if app not in free["features"]:
            raise ConfigError(f"the free plan must include {app}")
    for plan in plans:
        for feature in PAID_ONLY_FEATURES:
            if plan["id"] == "free" and feature in plan["features"]:
                raise ConfigError(f"{feature} is a paid feature and cannot be in the free plan")
    paid = [p for p in plans if p["id"] != "free"]
    for plan in paid:
        for feature in PAID_ONLY_FEATURES:
            if feature not in plan["features"]:
                raise ConfigError(f"paid plan {plan['id']!r} must list {feature}")
        for app in CORE_FREE_APPS:
            if app in plan["features"]:
                raise ConfigError(f"paid plan {plan['id']!r} must not gate {app}; use 'Everything in Free'")

    platforms = config["platforms"]
    if [p.get("id") for p in platforms] != list(PLATFORM_IDS):
        raise ConfigError(f"platforms must be exactly {list(PLATFORM_IDS)} in this order")
    for platform in platforms:
        status = platform.get("status")
        if status not in PLATFORM_STATUSES:
            raise ConfigError(f"platform {platform['id']!r} has invalid status {status!r}")
        if platform["id"] != "windows":
            for module in WINDOWS_ONLY_MODULES:
                if module in platform.get("modules", []):
                    raise ConfigError(f"platform {platform['id']!r} must not list {module} (Windows only)")
        url = platform.get("downloadUrl", "")
        if status == "available":
            if not url.startswith("https://"):
                raise ConfigError(f"platform {platform['id']!r} is available but has no https downloadUrl")
        elif url:
            raise ConfigError(f"platform {platform['id']!r} is {status}; remove its downloadUrl")
        for key in ("checksumUrl", "releaseUrl"):
            if platform.get(key) and not platform[key].startswith("https://"):
                raise ConfigError(f"platform {platform['id']!r}: {key} must be https")
        # Landing V4 §3.1: a direct installer download is offered only with its published SHA-256 checksum.
        if status == "available" and platform["id"] != "web" and not platform.get("checksumUrl"):
            raise ConfigError(f"platform {platform['id']!r}: a direct download needs its checksumUrl")


# ---------------------------------------------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------------------------------------------

def esc(value: str) -> str:
    return html.escape(value, quote=True)


# Line icons in one style (24 x 24, 1.75 stroke, round caps), drawn for this site.
ICONS = {
    "zap": '<path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    "target": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "todo": '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="m7.5 10 1.8 1.8 3.2-3.3M14.5 10.5h3M7.5 15.5h10"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M8 14h.01M12 14h.01M16 14h.01M8 17.5h.01M12 17.5h.01"/>',
    "notes": '<path d="M14 3H7a2.5 2.5 0 0 0-2.5 2.5v13A2.5 2.5 0 0 0 7 21h10a2.5 2.5 0 0 0 2.5-2.5V8.5L14 3Z"/><path d="M14 3v5.5h5.5M8.5 13h7M8.5 16.5h5"/>',
    "contacts": '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12.5" rx="2"/><path d="M8.5 20.5h7M12 16.5v4"/>',
    "laptop": '<rect x="4.5" y="5" width="15" height="10.5" rx="1.5"/><path d="M2.5 19h19"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "tablet": '<rect x="4" y="2.5" width="16" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "star": '<path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9L12 3.5Z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
    "chevron_left": '<path d="m15 6-6 6 6 6"/>',
    "chevron_right": '<path d="m9 6 6 6-6 6"/>',
    "cart": '<circle cx="9" cy="20" r="1.3"/><circle cx="18" cy="20" r="1.3"/><path d="M2.5 3.5h2.6l2.4 11.2a1.5 1.5 0 0 0 1.5 1.2h8.3a1.5 1.5 0 0 0 1.5-1.1l1.7-6.8H6.2"/>',
    "plane": '<path d="M17.8 19.2 16 11l3.5-3.5c1.5-1.5 2-3.5 1.3-4.3-.8-.7-2.8-.2-4.3 1.3L13 8 4.8 6.2a.6.6 0 0 0-.6.2l-.9.9a.5.5 0 0 0 .1.8L9 11l-3 3H3.5l-1 1 3 2 2 3 1-1V16.5l3-3 2.9 5.6a.5.5 0 0 0 .8.1l.9-.9a.6.6 0 0 0 .2-.6Z"/>',
    "graduation": '<path d="M22 9.5 12 4.5 2 9.5l10 5 10-5Z"/><path d="M6 11.5v5c0 1.4 2.7 3 6 3s6-1.6 6-3v-5M22 9.5v6"/>',
    "house": '<path d="M3.5 10.5 12 3.5l8.5 7"/><path d="M5.5 9v11h13V9"/><path d="M10 20v-6h4v6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18.5 14.2A6.5 6.5 0 0 1 21.5 20"/>',
    "cake": '<path d="M4 21h16M5 21v-7.5a1.5 1.5 0 0 1 1.5-1.5h11a1.5 1.5 0 0 1 1.5 1.5V21"/><path d="M5 16.5c1.2 0 1.8-1 3-1s1.8 1 3 1 1.8-1 3-1 1.8 1 3 1 1.8-1 2-1"/><path d="M12 12V8.5M12 6.5c-.8-.7-.8-1.8 0-3 .8 1.2.8 2.3 0 3Z"/>',
    "activity": '<path d="M21 12h-3.5l-2.5 7.5L9 4.5 6.5 12H3"/>',
    "hammer": '<path d="m14.5 12.5-8.6 8.6a2 2 0 0 1-2.8-2.8l8.6-8.6"/><path d="m17.6 15 4.4-4.4-2-2-1.4.4-2.6-2.6.4-1.4-2.4-2.4c-2-1.2-4.5-1-6.5.6L11 6.5l-1 2.5 5 5 2.6 1Z"/>',
    "utensils": '<path d="M4 2.5v6.5a2.5 2.5 0 0 0 2.5 2.5h0A2.5 2.5 0 0 0 9 9V2.5M6.5 2.5v19"/><path d="M19 15V2.5a4.5 4.5 0 0 0-4.5 4.5v6a2 2 0 0 0 2 2H19Zm0 0v6.5"/>',
    "paw": '<circle cx="6" cy="10" r="2"/><circle cx="10" cy="5.5" r="2"/><circle cx="15" cy="5.5" r="2"/><circle cx="19" cy="10" r="2"/><path d="M12.5 11.5c-2.8 0-6 3.5-6 6.2 0 1.7 1.4 2.8 3 2.8 1.2 0 2-.6 3-.6s1.8.6 3 .6c1.6 0 3-1.1 3-2.8 0-2.7-3.2-6.2-6-6.2Z"/>',
    "box": '<path d="M21 8 12 3 3 8v8l9 5 9-5V8Z"/><path d="m3 8 9 5 9-5M12 13v8M7.5 5.5l9 5"/>',
    "camera": '<path d="M14.5 4.5h-5L7.5 7H4.5A2 2 0 0 0 2.5 9v9a2 2 0 0 0 2 2h15a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2-2.5Z"/><circle cx="12" cy="13" r="3.5"/>',
    "sparkles": '<path d="M12 3.5 13.6 8.4 18.5 10l-4.9 1.6L12 16.5l-1.6-4.9L5.5 10l4.9-1.6L12 3.5Z"/><path d="M19 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2ZM5 3.5l.5 1.5 1.5.5-1.5.5L5 7.5 4.5 6 3 5.5 4.5 5 5 3.5Z"/>',
    "play": '<circle cx="12" cy="12" r="9"/><path d="m10 8.5 5.5 3.5-5.5 3.5v-7Z"/>',
}


def icon(name: str, cls: str = "icon", size: int = 24) -> str:
    return (f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            f'focusable="false">{ICONS[name]}</svg>')


def link_attrs(url: str) -> str:
    """External links open in the same tab; mail links and paths stay plain."""
    return f'href="{esc(url)}"'


# ---------------------------------------------------------------------------------------------------------------
# Phone mockup (concept): a phone-native to-do screen styled after the real dark Windows To-do UI.
# It is an illustration, not a screenshot of a released mobile app.
# ---------------------------------------------------------------------------------------------------------------

PHONE_SCREENS = {
    "myday": {
        "title": "My Day",
        "subtitle": "Saturday, November 21",
        "icon": "sun",
        "count": "3 open",
        "tasks": [
            {"title": "Book the dentist appointment", "meta": "Personal", "when": "Today 16:00", "star": True},
            {"title": "Buy groceries for the weekend", "meta": "Groceries", "when": "Today", "progress": "2 of 5",
             "accent": True},
            {"title": "Water the balcony plants", "meta": "Home", "when": "Today"},
            {"title": "Call Grandma", "meta": "Personal", "done": True},
        ],
        "add": "Add a task",
    },
    "groceries": {
        "title": "Groceries",
        "subtitle": "Personal list",
        "icon": "list",
        "count": "4 open",
        "tasks": [
            {"title": "Oat milk", "meta": "Groceries"},
            {"title": "Fresh basil", "meta": "Groceries", "star": True},
            {"title": "Coffee beans", "meta": "Groceries"},
            {"title": "Bread", "meta": "Groceries", "done": True},
        ],
        "add": "Add an item",
    },
}


M_DOT = '<span class="m-dot">·</span>'


def phone(screen: str, label: str, size: str = "lg") -> str:
    data = PHONE_SCREENS[screen]
    rows = []
    for task in data["tasks"]:
        classes = ["m-task"]
        if task.get("done"):
            classes.append("is-done")
        if task.get("accent"):
            classes.append("has-accent")
        meta = [f'<span>{esc(task["meta"])}</span>']
        if task.get("when"):
            meta.append(f'<span class="m-when">{icon("calendar", "m-ico", 12)}{esc(task["when"])}</span>')
        if task.get("progress"):
            meta.append(f'<span class="m-progress"><span class="m-bar"><span></span></span>{esc(task["progress"])}</span>')
        star = icon("star", "m-star is-on" if task.get("star") else "m-star", 18)
        check = icon("check", "m-check-mark", 12) if task.get("done") else ""
        rows.append(
            f'<li class="{" ".join(classes)}"><span class="m-check">{check}</span>'
            f'<span class="m-body"><span class="m-title">{esc(task["title"])}</span>'
            f'<span class="m-meta">{M_DOT.join(meta)}</span></span>{star}</li>'
        )
    return f"""<figure class="phone phone--{size}" data-concept="mobile-ui">
  <div class="phone-frame" role="img" aria-label="{esc(label)}">
    <div class="phone-screen" aria-hidden="true">
      <div class="m-status"><span>9:41</span><span class="m-island"></span><span class="m-signal"><i></i><i></i><i></i></span></div>
      <div class="m-top">
        <img src="/images/alondra1-logo-96.png" alt="" width="22" height="22">
        <span class="m-app">Alondra1</span>
        <span class="m-avatar">A</span>
      </div>
      <div class="m-head">
        {icon(data["icon"], "m-head-ico", 26)}
        <div><p class="m-h1">{esc(data["title"])}</p><p class="m-sub">{esc(data["subtitle"])}</p></div>
        <span class="m-count">{esc(data["count"])}</span>
      </div>
      <ul class="m-list">{"".join(rows)}</ul>
      <div class="m-add">{icon("plus", "m-ico", 16)}<span>{esc(data["add"])}</span></div>
      <div class="m-tabs"><span class="is-active">{icon("sun", "m-ico", 18)}My Day</span><span>{icon("star", "m-ico", 18)}Important</span><span>{icon("calendar", "m-ico", 18)}Planned</span><span>{icon("list", "m-ico", 18)}Lists</span></div>
    </div>
  </div>
</figure>"""


# ---------------------------------------------------------------------------------------------------------------
# Sections generated from data
# ---------------------------------------------------------------------------------------------------------------

def auth_links(config: dict, where: str) -> str:
    """One Sign in control (Landing V4 §7.1): the same passwordless flow signs people in and creates accounts.
    Shown only when a verified destination is configured (no dead buttons)."""
    url = config["links"]["login"] or config["links"]["register"]
    if not url:
        return ""
    return f'<a class="nav-link {where}-signin" {link_attrs(url)} data-cta="sign-in" data-section="header">Sign in</a>'


def secondary_cta(config: dict) -> str:
    """A registration-minded CTA that opens the same unified sign-in flow."""
    url = config["links"]["register"] or config["links"]["login"]
    if not url:
        return ""
    return (f'<a class="button button--ghost button--lg" {link_attrs(url)} data-cta="start-free" data-section="final">'
            'Start for free</a>')


def demo_url(config: dict) -> str:
    """The Web app's demo entry on this environment's own Web origin; empty when the demo is off."""
    demo = config.get("demo", {})
    if not demo.get("enabled") or not config.get("webAppUrl"):
        return ""
    return config["webAppUrl"].rstrip("/") + "/" + demo.get("path", "demo")


def demo_cta(config: dict, where: str) -> str:
    """Try the demo (FEATURES_EXTENSION D.2): beside the main actions in the hero and the closing section, and in the
    navigation (desktop and the mobile menu). No credentials or identifiers in the link."""
    url = demo_url(config)
    if not url:
        return ""
    label = esc(config["demo"].get("label", "Try the demo"))
    if where == "nav":
        return f'<li><a class="nav-link nav-link--demo" {link_attrs(url)} data-cta="demo" data-section="nav">{label}</a></li>'
    return (f'<a class="button button--secondary button--lg" {link_attrs(url)} data-demo-cta="{where}" data-cta="demo" '
            f'data-section="{where}">{label}</a>')


def scenario_url(config: dict, scenario: str) -> str:
    """Try this list: the demo entry with an allowlisted scenario id (only once the demo supports scenarios)."""
    base = demo_url(config)
    if not base or not config["demo"].get("scenarios"):
        return ""
    if scenario not in USE_CASE_IDS:
        raise ConfigError(f"unknown demo scenario {scenario!r}")
    return f"{base}?scenario={scenario}"


def available(config: dict) -> list[str]:
    by_id = {p["id"]: p for p in config["platforms"]}
    return [pid for pid in DOWNLOAD_PLATFORMS if by_id[pid]["status"] == "available"]


PLATFORM_NAMES = {"windows": "Windows", "web": "Web", "android": "Android"}


def listing(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def hero_lede(config: dict) -> str:
    """Landing V4 §2.1, naming only platforms whose availability is verified in this environment."""
    base = "From shopping lists to travel plans, study goals and everyday routines, Alondra1 helps you stay organized"
    ready = available(config)
    if not ready:
        return base + "."
    suffix = " (test versions)" if config.get("environment") == "dev" else ""
    return f"{base} across {listing([PLATFORM_NAMES[p] for p in ready])}{suffix}."


# Section 3 copy per platform: label, icon, benefit, call to action.
SHOWCASE = {
    "windows": ("Windows", "monitor", "At your desk: To-do with Mail, Calendar, Notes and Contacts.", "Get Windows app"),
    "web": ("Web", "monitor", "Anywhere, in your browser. Nothing to install.", "Open Web App"),
    "android": ("Android", "phone", "On the go: your lists, notes and calendar in your pocket.", "Get Android app"),
}


def _srcset(files: dict) -> str:
    return ", ".join(f"/images/{esc(name)} {int(w)}w" for w, name in sorted(files.items(), key=lambda kv: int(kv[0])))


def screenshot_img(shot: dict, sizes: str, lazy: bool = True) -> str:
    """A responsive screenshot: WebP where the browser supports it, the PNG files otherwise."""
    files = shot["files"]
    widest = max(files, key=int)
    loading = ' loading="lazy"' if lazy else ""
    img = (f'<img src="/images/{esc(files[widest])}" srcset="{_srcset(files)}" sizes="{sizes}" alt="{esc(shot["alt"])}" '
           f'width="{shot["width"]}" height="{shot["height"]}"{loading} decoding="async">')
    if shot.get("webp"):
        return f'<picture><source type="image/webp" srcset="{_srcset(shot["webp"])}" sizes="{sizes}">{img}</picture>'
    return img


SHOT_SIZES = {"android": "(min-width: 1024px) 300px, 70vw", "windows": "(min-width: 1024px) 560px, 92vw",
              "web": "(min-width: 1024px) 560px, 92vw"}


def platform_previews(config: dict) -> str:
    """Section 3: one preview per platform with its real screenshot (when captured), truthful status and its CTA.
    Native apps lead to their Downloads card; the Web app link is direct."""
    by_id = {p["id"]: p for p in config["platforms"]}
    out = []
    for pid in DOWNLOAD_PLATFORMS:
        p = by_id[pid]
        label, icon_name, benefit, cta_label = SHOWCASE[pid]
        shot = config.get("screenshots", {}).get(pid)
        figure = f'<div class="preview-shot">{screenshot_img(shot, SHOT_SIZES[pid])}</div>' if shot else ""
        is_available = p["status"] == "available"
        if pid == "web" and is_available:
            action = (f'<a class="button button--secondary button--sm" {link_attrs(p["downloadUrl"])} '
                      f'data-platform-cta="web">{esc(cta_label)}</a>')
        elif pid == "web":
            action = f'<span class="status status--{esc(p["status"])}">{STATUS_TEXT[p["status"]]}</span>'
        else:
            text = cta_label if is_available else f"{label}: {STATUS_TEXT[p['status']].lower()}"
            action = (f'<a class="button button--secondary button--sm" href="/downloads/#{esc(pid)}" '
                      f'data-platform-cta="{esc(pid)}">{esc(text)}</a>')
        badge = ' <span class="preview-badge">Test version</span>' if is_available and config.get("environment") == "dev" else ""
        kind = "" if shot else " preview--text"
        out.append(f"""<li class="preview preview--{esc(pid)}{kind}" data-preview="{esc(pid)}">
  {figure}
  <div class="preview-body">
    <h3 class="preview-name"><span class="preview-icon">{icon(icon_name, "icon", 22)}</span>{esc(label)}{badge}</h3>
    <p class="preview-text">{esc(benefit)}</p>
    {action}
  </div>
</li>""")
    return "\n".join(out)


def use_cases_html(config: dict) -> str:
    """Section 4: 14 cards from the catalog. Each checklist is real HTML: visitors can tick tasks; nothing is sent."""
    cards = []
    for case in config["useCases"]:
        cid = esc(case["id"])
        done = sum(1 for t in case["tasks"] if t["completed"])
        rows = "".join(
            f'<li><label class="uc-task"><input type="checkbox" data-task="{esc(t["id"])}"'
            f'{" checked" if t["completed"] else ""}><span class="uc-box" aria-hidden="true">{icon("check", "uc-tick", 14)}'
            f'</span><span class="uc-task-title">{esc(t["title"])}</span></label></li>'
            for t in case["tasks"])
        url = scenario_url(config, case["id"])
        cta = ""
        if url:
            cta = (f'<a class="uc-try" {link_attrs(url)} data-scenario-cta="{cid}">Try this list'
                   f'<span class="visually-hidden">: {esc(case["listTitle"])}</span>{icon("chevron_right", "icon icon--sm", 16)}</a>')
        cards.append(f"""<li class="uc-card uc--{esc(case["accent"])}" data-scenario="{cid}">
  <p class="uc-label"><span class="uc-icon">{icon(case["icon"], "icon", 22)}</span>{esc(case["label"])}</p>
  <h3 class="uc-headline">{esc(case["headline"])}</h3>
  <p class="uc-desc">{esc(case["description"])}</p>
  <div class="uc-list" role="group" aria-labelledby="uc-{cid}-title">
    <div class="uc-list-head"><p class="uc-list-title" id="uc-{cid}-title">{esc(case["listTitle"])}</p>
      <span class="uc-count" data-count aria-live="polite">{done} of 5 done</span></div>
    <progress class="uc-progress" max="5" value="{done}" aria-hidden="true"></progress>
    <ul class="uc-tasks">{rows}</ul>
  </div>
  {cta}
</li>""")
    return "\n".join(cards)


MAGIC_EXAMPLE = ("Help me prepare for a week-long summer vacation.",
                 ["Check travel documents", "Book accommodation", "Plan transport", "Create a packing list",
                  "Prepare home before leaving"])


def magic_lists(config: dict) -> str:
    """Section 6: a fixed example of Plan for me. Nothing is generated here: no model call from the landing page."""
    prompt, tasks = MAGIC_EXAMPLE
    rows = "".join(f'<li>{icon("check", "plan-check", 18)}<span>{esc(t)}</span></li>' for t in tasks)
    web = config.get("webApp", {})
    cta = ""
    if web.get("enabled") and config.get("webAppUrl"):
        cta = (f'<a class="button button--secondary" {link_attrs(config["webAppUrl"])} data-cta="plan-for-me" '
               'data-section="magic-lists">Use Plan for me in the Web app</a>')
    return f"""<!-- 6. Magic Lists: Plan for me, shown with a fixed example -->
    <section class="section magic-section" id="plan-for-me" aria-labelledby="magic-title">
      <div class="container magic-inner">
        <div class="magic-copy">
          <p class="eyebrow eyebrow--icon">{icon("sparkles", "icon icon--sm", 18)} Plan for me</p>
          <h2 id="magic-title">From an idea to a plan in seconds.</h2>
          <p class="section-intro">Describe what you want to get done, and Plan for me suggests a list you can edit before
            anything is saved. It needs an account, and your plan sets how many lists you can make.</p>
          {cta}
        </div>
        <figure class="magic-example">
          <figcaption class="magic-tag">Example</figcaption>
          <p class="magic-prompt"><span class="visually-hidden">Example request: </span>“{esc(prompt)}”</p>
          <p class="magic-result-title" id="magic-result-title">Summer vacation <span class="visually-hidden">(example result)</span></p>
          <ul class="magic-result" aria-labelledby="magic-result-title">{rows}</ul>
        </figure>
      </div>
    </section>"""


def demo_section(config: dict) -> str:
    """Section 7: the interactive demo, only where it runs."""
    url = demo_url(config)
    if not url:
        return ""
    label = esc(config["demo"].get("label", "Try the demo"))
    points = ["No account, no email, nothing to install.", "The real Web app with sample lists, notes and a calendar.",
              "Reset it whenever you like. Nothing you do leaves the demo."]
    items = "".join(f'<li>{icon("check", "plan-check", 18)}<span>{esc(p)}</span></li>' for p in points)
    return f"""<!-- 7. Interactive demo -->
    <section class="section section--tint demo-section" id="demo" aria-labelledby="demo-title">
      <div class="container demo-inner">
        <div class="demo-copy">
          <h2 id="demo-title">See it for yourself.</h2>
          <p class="section-intro">Open the Web app with sample data and try everything, right in your browser.</p>
        </div>
        <ul class="demo-points">{items}</ul>
        <a class="button button--primary button--lg" {link_attrs(url)} data-demo-cta="section" data-cta="demo" data-section="demo">{icon("play", "icon", 20)}{label}</a>
      </div>
    </section>"""


def web_app_cta(config: dict) -> str:
    """The Web app button appears only once the Web app is verified (webApp.enabled) for this environment."""
    web = config.get("webApp", {})
    if not web.get("enabled") or not config.get("webAppUrl"):
        return ""
    return f'<a class="button button--secondary" {link_attrs(config["webAppUrl"])}>{esc(web.get("label", "Open Web App"))}</a>'


def robots_meta(config: dict) -> str:
    return '<meta name="robots" content="noindex, nofollow">' if config.get("noindex") else ""


def plans_note(config: dict) -> str:
    note = config.get("plansNote", "")
    return f'<p class="plans-note">{esc(note)}</p>' if note else ""


def plans_html(config: dict) -> str:
    cards = []
    for plan in config["plans"]:
        featured = " plan--featured" if plan["featured"] else ""
        is_free = plan["id"] == "free"
        items = []
        for feature in plan["features"]:
            items.append(f'<li>{icon("check", "plan-check", 18)}<span>{esc(feature)}</span></li>')
        period = f'<span class="plan-period">{esc(plan["periodLabel"])}</span>' if plan["periodLabel"] else ""
        price_cls = "plan-price" if is_free or plan["enabled"] else "plan-price plan-price--pending"
        if plan["enabled"]:
            cta = (f'<a class="button {"button--primary" if plan["featured"] else "button--secondary"} button--block" '
                   f'{link_attrs(plan["ctaUrl"])}>{esc(plan["ctaLabel"])}</a>')
            note = ""
        else:
            cta = (f'<button class="button button--secondary button--block" type="button" disabled '
                   f'aria-describedby="plan-{esc(plan["id"])}-note">{esc(plan["ctaLabel"])}</button>')
            note = (f'<p class="plan-note" id="plan-{esc(plan["id"])}-note">{icon("clock", "icon icon--sm", 16)}'
                    f'Not available yet. The free plan works without it.</p>')
        badge = '<span class="plan-badge">Cloud sync + Archive</span>' if not is_free else '<span class="plan-badge plan-badge--free">Free core apps</span>'
        cards.append(f"""<article class="plan{featured}" data-plan="{esc(plan["id"])}">
  <header class="plan-head">{badge}<h3>{esc(plan["name"])}</h3><p class="plan-desc">{esc(plan["description"])}</p></header>
  <p class="{price_cls}">{esc(plan["priceLabel"])}{period}</p>
  <ul class="plan-features">{"".join(items)}</ul>
  {cta}
  {note}
</article>""")
    return "\n".join(cards)


STATUS_TEXT = {"available": "Available", "comingSoon": "Coming soon", "notSupported": "Not available"}
PLATFORM_ICON = {"windows": "monitor", "macos": "laptop", "android": "phone", "ios": "phone", "tablet": "tablet",
                 "web": "monitor"}


DOWNLOAD_COPY = {
    "windows": ("Download for Windows", "Your tasks with Mail, Calendar, Notes and Contacts on your PC."),
    "web": ("Open Web App", "No installation. Your lists in any browser, wherever you are."),
    "android": ("Get Android App", "Your lists, notes and calendar on your phone."),
}


def platforms_html(config: dict, ids: tuple[str, ...] = DOWNLOAD_PLATFORMS) -> str:
    """Downloads page cards (Landing V4 §3.1), in the given order; each is the target of its own deep link
    (/downloads/#windows). Only verified destinations get an action; the rest show their status."""
    by_id = {p["id"]: p for p in config["platforms"]}
    demo = demo_url(config)
    cards = []
    for pid in ids:
        p = by_id[pid]
        status = p["status"]
        action_label, benefit = DOWNLOAD_COPY[pid]
        facts = []
        if p.get("channel"):
            facts.append(f'<li class="platform-channel">{esc(p["channel"])}</li>')
        if p.get("requirements"):
            facts.append(f"<li>{esc(p['requirements'])}</li>")
        if p.get("modules"):
            facts.append(f'<li>{esc(", ".join(p["modules"]))}</li>')
        if p.get("note"):
            facts.append(f'<li class="platform-note">{esc(p["note"])}</li>')
        links = []
        if status == "available" and p.get("releaseUrl"):
            links.append(f'<a {link_attrs(p["releaseUrl"])}>Release notes</a>')
        if status == "available" and p.get("checksumUrl"):
            links.append(f'<a {link_attrs(p["checksumUrl"])}>SHA-256 checksum</a>')
        actions = []
        if status == "available":
            kind = "web" if pid == "web" else "download"
            actions.append(f'<a class="button button--primary" {link_attrs(p["downloadUrl"])} data-acquire="{esc(pid)}" '
                           f'data-action="{kind}">{esc(action_label)}</a>')
            if pid == "web" and demo:
                actions.append(f'<a class="button button--secondary" {link_attrs(demo)} data-acquire="web" data-action="demo">'
                               f'{esc(config["demo"].get("label", "Try the demo"))}</a>')
        else:
            actions.append(f'<span class="status status--{esc(status)}">{STATUS_TEXT[status]}</span>')
        shot = config.get("screenshots", {}).get(pid)
        figure = f'<div class="platform-shot">{screenshot_img(shot, SHOT_SIZES[pid])}</div>' if shot else ""
        cards.append(f"""<li class="platform platform--{esc(status)}" id="{esc(pid)}" data-platform="{esc(pid)}" data-status="{esc(status)}">
  {figure}
  <span class="platform-icon">{icon(PLATFORM_ICON[pid], "icon", 28)}</span>
  <h2 class="platform-name">{esc(p["label"])}<span class="platform-suggested" hidden>Suggested for this device</span></h2>
  <p class="platform-sub">{esc(benefit)}</p>
  <ul class="platform-facts">{"".join(facts)}</ul>
  <div class="platform-actions">{"".join(actions)}</div>
  {f'<p class="platform-links">{" · ".join(links)}</p>' if links else ""}
</li>""")
    return "\n".join(cards)


def fill(template: str, values: dict[str, str]) -> str:
    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"template placeholder {{{{{key}}}}} has no value")
        return values[key]

    return re.sub(r"\{\{\s*([A-Z0-9_]+)\s*\}\}", replace, template)


def chrome(config: dict, page: str, year: int) -> dict[str, str]:
    """The shared header and footer. On the home page anchors stay on the page; elsewhere they lead back to it."""
    home = page == "home"
    values = {
        "BRAND_HREF": "#top" if home else "/",
        "BRAND_FOOTER_LABEL": "Back to top" if home else "Alondra1 home",
        "HOME": "" if home else "/",
        "DOWNLOADS_CURRENT": ' aria-current="page"' if page == "downloads" else "",
        "AUTH_DESKTOP": auth_links(config, "header"),
        "AUTH_MENU": auth_links(config, "menu"),
        "DEMO_NAV": demo_cta(config, "nav"),
        "FOOTER_LINKS": footer_links(config),
        "COOKIE_SETTINGS": cookie_settings(config),
        "YEAR": str(year),
        "ICON_MENU": icon("menu"),
        "ICON_CLOSE": icon("close"),
    }
    return {"HEADER": fill((PARTIALS / "header.html").read_text(encoding="utf-8"), values).strip(),
            "FOOTER": fill((PARTIALS / "footer.html").read_text(encoding="utf-8"), values).strip()}


def footer_links(config: dict) -> str:
    links = config["links"]
    items = [(label, links[key]) for key, label in (("privacy", "Privacy"), ("terms", "Terms"), ("contact", "Contact"))
             if links[key]]
    if config.get("feedbackUrl"):
        items.append(("Feedback", config["feedbackUrl"]))
    return "".join(f'<li><a {link_attrs(url)}>{label}</a></li>' for label, url in items)


# ---------------------------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------------------------

def fingerprint(src: Path, out_dir: Path) -> str:
    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()[:10]
    name = f"{src.stem}.{digest}{src.suffix}"
    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / name).write_bytes(data)
    return f"/assets/{name}"


def analytics_tags(config: dict, out_dir: Path) -> str:
    """The consent script (Consent Mode v2 defaults, then GTM only after the visitor accepts).

    Empty when no container id is configured: no banner, no Google code at all.
    """
    gtm = config.get("gtmId")
    if not gtm:
        return ""
    src = fingerprint(STATIC / "consent.js", out_dir)
    return f'<script src="{src}" data-gtm-id="{esc(gtm)}"></script>'


def consent_banner(config: dict) -> str:
    """Small, non-blocking banner. Accept and Decline look the same: refusing is as easy as agreeing."""
    if not config.get("gtmId"):
        return ""
    privacy = config["links"]["privacy"]
    more = f' <a {link_attrs(privacy)}>Privacy</a>' if privacy else ""
    return f"""<section class="consent" id="consent" aria-label="Cookie consent" hidden>
    <p class="consent-text">We use analytics cookies only if you agree.{more}</p>
    <div class="consent-actions">
      <button class="consent-btn" type="button" data-consent="denied">Decline</button>
      <button class="consent-btn" type="button" data-consent="granted">Accept</button>
    </div>
  </section>"""


def cookie_settings(config: dict) -> str:
    """Footer control to change the choice later (shown by consent.js; hidden without JavaScript)."""
    if not config.get("gtmId"):
        return ""
    return '<button class="footer-button" type="button" data-consent-settings hidden>Cookie settings</button>'


def env_banner(config: dict) -> str:
    """Dev is the development and test version: say so on every view, and that it is not a finished service."""
    if config.get("environment") != "dev":
        return ""
    return ('<div class="env-banner" role="note"><strong>Development and test version.</strong> '
            'This is where Alondra1 is built and tested, not a finished commercial service. '
            'Use it with test data; features and data may change.</div>')


def dev_notes(config: dict) -> str:
    """Dev only (Dev-only spec WWW-02): what testers need to know, stated plainly and truthfully."""
    if config.get("environment") != "dev":
        return ""
    manage = config["links"].get("account", "")
    account = f'<a {link_attrs(manage)}>account page</a>' if manage else "account page"
    feedback = config.get("feedbackUrl", "")
    report = (f'<a {link_attrs(feedback)}>Report a problem or an idea</a> on GitHub. Reports there are public: describe '
              'what happened and which app and version you used, but never include personal data, sign-in codes or '
              'screenshots of private content.') if feedback else "Feedback by email is not set up yet."
    items = [
        ("Works without an account",
         "Tasks, lists, reminders and notes are kept on your device and work offline. No sign-in is needed."),
        ("Cloud Sync is optional",
         "Sign in with a six-digit code sent to your email address, then turn on Cloud Sync for a space. Nothing is "
         "uploaded before you do. Mail and Contacts are in the Windows app only, and Cloud Sync does not upload them."),
        ("Test plans",
         "Cloud Sync needs a plan. In this test version there is no payment: the developer grants a time-limited test "
         "plan on request."),
        ("Your test data",
         "Synced data is stored on the Alondra1 Dev server in Germany and kept across updates. Encrypted backups are "
         f"kept on that server for 35 days. Use test data, not sensitive information. You can delete your account on the {account}; "
         "the data in the apps on your devices stays there."),
        ("Feedback", report),
    ]
    rows = "\n".join(f'          <li class="feature-card"><h3>{esc(title)}</h3><p>{text}</p></li>' for title, text in items)
    return f"""<section class="section section--tint" id="test-version" aria-labelledby="test-title">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow">Development and test version</p>
          <h2 id="test-title">Before you try it</h2>
        </div>
        <ul class="feature-grid">
{rows}
        </ul>
      </div>
    </section>"""


def page_values(config: dict, css: str, js: str, year: int, analytics: str, page: str) -> dict[str, str]:
    values = {
        "ANALYTICS": analytics,
        "SITE_URL": esc(config["siteUrl"]),
        "CSS": css,
        "JS": js,
        "YEAR": str(year),
        "ROBOTS_META": robots_meta(config),
        "ENV_BANNER": env_banner(config),
        "CONSENT_BANNER": consent_banner(config),
        **chrome(config, page, year),
    }
    values.update({f"ICON_{name.upper()}": icon(name) for name in ICONS})
    return values


def tidy(page: str) -> str:
    # Empty placeholders leave indentation behind: no trailing whitespace in the output.
    return re.sub(r"[ \t]+$", "", page, flags=re.MULTILINE)


def render(config: dict, css: str, js: str, year: int, analytics: str = "") -> str:
    values = page_values(config, css, js, year, analytics, "home")
    values.update({
        "SECONDARY_CTA": secondary_cta(config),
        "DEMO_CTA_HERO": demo_cta(config, "hero"),
        "DEMO_CTA_FINAL": demo_cta(config, "final"),
        "DEV_NOTES": dev_notes(config),
        "PLANS_NOTE": plans_note(config),
        "HERO_PHONE": phone("myday", "Illustration of the Alondra1 mobile to-do app showing My Day with four personal tasks"),
        "HERO_LEDE": esc(hero_lede(config)),
        "SHOWCASE_INTRO": "Use Alondra1 on Windows at your desk, on the web anywhere, and on Android on the go.",
        "PLATFORM_PREVIEWS": platform_previews(config),
        "UC_COUNT": str(len(config["useCases"])),
        "USE_CASES": use_cases_html(config),
        "MAGIC_LISTS": magic_lists(config),
        "DEMO_SECTION": demo_section(config),
        "PLANS": plans_html(config),
    })
    return tidy(fill(TEMPLATE.read_text(encoding="utf-8"), values))


def render_downloads(config: dict, css: str, js: str, year: int, analytics: str = "") -> str:
    """The dedicated Downloads page (/downloads/): where Downloads and every Get App lead."""
    values = page_values(config, css, js, year, analytics, "downloads")
    values.update({"DOWNLOAD_CARDS": platforms_html(config)})
    return tidy(fill(DOWNLOADS_TEMPLATE.read_text(encoding="utf-8"), values))


# ---------------------------------------------------------------------------------------------------------------
# Privacy, Terms, Contact
# ---------------------------------------------------------------------------------------------------------------

def load_legal(path: Path = LEGAL) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("$comment", None)
    for key in LEGAL_FIELDS:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"legal.{key} must be set (use a [PLACEHOLDER] until it is known)")
        if key.endswith("Email") and not PLACEHOLDER.fullmatch(value) and not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+\.[a-z]{2,}", value):
            raise ConfigError(f"legal.{key} must be an email address, got {value!r}")
    unknown = set(data) - set(LEGAL_FIELDS)
    if unknown:
        raise ConfigError(f"unknown legal fields: {', '.join(sorted(unknown))}")
    return data


def legal_placeholders(legal: dict) -> list[str]:
    """Fields still holding a [PLACEHOLDER]."""
    return [key for key in LEGAL_FIELDS if PLACEHOLDER.search(legal[key])]


def render_legal(slug: str, config: dict, legal: dict, css: str, year: int, analytics: str, draft: bool) -> str:
    def field(match: re.Match) -> str:
        key = match.group(1)
        if key not in legal:
            raise KeyError(f"legal page {slug}: unknown field {{{{{key}}}}}")
        return esc(legal[key])

    body = re.sub(r"\{\{([a-z][A-Za-z]*)\}\}", field, (LEGAL_DIR / f"{slug}.html").read_text(encoding="utf-8"))
    title, description = LEGAL_PAGES[slug]
    notice = ('<p class="legal-draft" role="note"><strong>Draft.</strong> Details shown [in brackets] are not filled in '
              'yet, and the text still needs legal review. This page is not published on alondra1.com until then.</p>'
              if draft else "")
    values = {
        "TITLE": esc(title), "DESCRIPTION": esc(description), "ROBOTS_META": robots_meta(config),
        "SITE_URL": esc(config["siteUrl"]), "PATH": f"/{slug}/", "CSS": css, "ANALYTICS": analytics,
        "DRAFT_NOTICE": notice, "BODY": body, "FOOTER_LINKS": footer_links(config), "YEAR": str(year),
        "COOKIE_SETTINGS": cookie_settings(config), "CONSENT_BANNER": consent_banner(config),
    }
    page = re.sub(r"\{\{\s*([A-Z0-9_]+)\s*\}\}", lambda m: values[m.group(1)], (LEGAL_DIR / "page.html").read_text(encoding="utf-8"))
    return re.sub(r"[ \t]+$", "", page, flags=re.MULTILINE)


def build(out: Path, env: dict[str, str] | None = None, year: int | None = None, environment: str | None = None,
          legal_path: Path = LEGAL) -> dict:
    config = load_config(env=env, environment=environment)
    legal = load_legal(legal_path)
    missing = legal_placeholders(legal)
    # Drafts are shown on dev and in local builds. Prod publishes the pages only when every detail is filled in, and
    # without a published privacy policy it does not load analytics at all.
    publish_legal = not missing or environment != "prod"
    if publish_legal:
        for slug in LEGAL_PAGES:
            if not config["links"][slug]:
                config["links"][slug] = f"/{slug}/"
    elif config.get("gtmId"):
        config["gtmId"] = ""
        print(f"note: prod analytics off until config/legal.json is complete (missing: {', '.join(missing)})", file=sys.stderr)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(PUBLIC, out)
    css = fingerprint(STATIC / "styles.css", out)
    js = fingerprint(STATIC / "main.js", out)
    year = year or _dt.date.today().year
    analytics = analytics_tags(config, out)
    (out / "index.html").write_text(render(config, css, js, year, analytics), encoding="utf-8", newline="\n")
    (out / "downloads").mkdir(parents=True, exist_ok=True)
    (out / "downloads" / "index.html").write_text(render_downloads(config, css, js, year, analytics),
                                                  encoding="utf-8", newline="\n")
    legal_paths = []
    if publish_legal:
        for slug in LEGAL_PAGES:
            if config["links"][slug] != f"/{slug}/":
                continue  # an external page is configured for this link
            (out / slug).mkdir(parents=True, exist_ok=True)
            (out / slug / "index.html").write_text(render_legal(slug, config, legal, css, year, analytics, bool(missing)),
                                                   encoding="utf-8", newline="\n")
            legal_paths.append(f"/{slug}/")

    site = config["siteUrl"]
    if config["noindex"]:
        # dev and other non-public variants: keep crawlers out entirely (nginx adds X-Robots-Tag as well).
        (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8", newline="\n")
    else:
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {site}/sitemap.xml\n",
                                        encoding="utf-8", newline="\n")
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{site}/</loc></url>\n"
            f"  <url><loc>{site}/downloads/</loc></url>\n"
            + "".join(f"  <url><loc>{site}{path}</loc></url>\n" for path in legal_paths)
            + "</urlset>\n", encoding="utf-8", newline="\n")
    not_found = (ROOT / "src" / "404.html").read_text(encoding="utf-8").replace("{{CSS}}", css)
    (out / "404.html").write_text(not_found, encoding="utf-8", newline="\n")

    missing = [k for k in ("login", "register") if not config["links"][k]]
    if missing:
        print(f"note: {', '.join(missing)} URL not configured; the matching buttons are hidden", file=sys.stderr)
    return config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--env", choices=ENVIRONMENTS, help="build one variant into --out (default: every variant)")
    args = parser.parse_args(argv)
    try:
        if args.env:
            build(args.out, environment=args.env)
            print(f"built {args.out} ({args.env})")
        else:
            if args.out.exists():
                shutil.rmtree(args.out)
            for environment in ENVIRONMENTS:
                build(args.out / environment, environment=environment)
                print(f"built {args.out / environment}")
    except ConfigError as error:
        print(f"config error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
