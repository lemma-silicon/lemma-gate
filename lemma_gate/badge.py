"""A small SVG picture of one attestation, for a README.

It shows what the record says and nothing nicer: the disposition with its open points, and the
certified kill rate of the hidden faults. The hash of the record stands in the picture, so anybody
can see which one it is about, and ``--link`` makes the picture lead there.
"""

import hashlib
import json
import math
import re
from html import escape

from . import lvef

COLORS = {
    "CRITERIA_MET": "#0F766E",
    "CONDITIONAL": "#9A4A07",
    "REVIEW_REQUIRED": "#B42318",
}
OTHER = "#566479"  # no judgement: INCOMPLETE, INCONCLUSIVE, UNSUPPORTED, NOT_ASSESSED
WIDE, NARROW, USUAL = "mwMW%@", "iljtfr.,:;|()[] 1", 6.7
LINK = re.compile(r"https://[^\s\"'<>]+")


class BadgeError(ValueError):
    """The badge would show something that the record does not say."""


def words(attestation: dict) -> str:
    """For example ``Conditional (1 advisory) · 96.9 % certified, held-out``."""
    if not lvef.is_record(attestation):
        raise BadgeError("the attestation is no LVEF record. lemma-gate 0.9.0 and later write one")
    shown = lvef.label(attestation)
    if shown == attestation["disposition"]:  # a record of LVEF 1.0 has only this word
        shown = shown.replace("_", " ").capitalize()
    score = attestation["stages"]["mutation"].get("held_out") or {}
    basis = "certified" if "certified_kill_rate" in score else "effective"
    rate = score.get(f"{basis}_kill_rate")
    return shown if rate is None else f"{shown} · {_percent(rate)} {basis}, held-out"


def _percent(rate: float) -> str:
    """Never rounded up: 99.96 % is not 100 %."""
    return f"{math.floor(rate * 1000 + 1e-9) / 10:g} %"


def width(text: str) -> int:
    """About the width of the text in pixels. ``textLength`` makes the picture keep to it."""
    size = sum(9.5 if c in WIDE else 4.2 if c in NARROW else USUAL for c in text)
    return round(size) + 14


def svg(record: bytes, link: str = "") -> str:
    if link and not LINK.fullmatch(link):
        raise BadgeError("--link must be an address that begins with https://")
    try:
        attestation = json.loads(record)
        right = words(attestation)
    except (ValueError, KeyError, TypeError) as error:
        if isinstance(error, BadgeError):
            raise
        raise BadgeError(f"this is no attestation: {error}") from error
    left = attestation["schema_version"].replace("lvef-", "LVEF ")
    color = COLORS.get(attestation["disposition"], OTHER)
    digest = hashlib.sha256(record).hexdigest()
    a, b = width(left), width(right)
    title = escape(f"{attestation['top']}: {left}, {right}")
    body = f"""<title>{title}</title>
<desc>lemma-gate {escape(attestation["tools"]["lemma-gate"])}, record sha256:{digest}</desc>
<clipPath id="r"><rect width="{a + b}" height="20" rx="4"/></clipPath>
<g clip-path="url(#r)"><rect width="{a}" height="20" fill="#1F2937"/>\
<rect x="{a}" width="{b}" height="20" fill="{color}"/></g>
<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">\
<text x="{a / 2:g}" y="14" textLength="{a - 14}">{escape(left)}</text>\
<text x="{a + b / 2:g}" y="14" textLength="{b - 14}">{escape(right)}</text></g>"""
    if link:
        body = f'<a href="{escape(link)}">\n{body}\n</a>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{a + b}" height="20" role="img" '
        f'aria-label="{title}">\n{body}\n</svg>\n'
    )


def markdown(picture: str, link: str = "") -> str:
    """What goes into a README. A picture there cannot carry its own link."""
    shown = f"![What this suite catches]({picture})"
    return f"[{shown}]({link})" if link else shown
