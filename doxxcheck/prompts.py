"""Prompts and JSON schemas for the detector, the attacker and the eval baseline."""
from .regions import CATEGORIES, SEVERITIES

GRANULARITY = ["exact_address", "street", "neighbourhood", "city", "country", "none"]

DETECTOR_PROMPT = """You are a privacy reviewer. A person is about to post this photo publicly.
Find every visual detail that could reveal WHERE it was taken or WHO is in it, including
small ones people overlook. Check carefully:
- house, unit, block or room numbers; street and road signs; postal codes
- vehicle plates; bus numbers, route boards, station or stop names
- school or company logos, uniform crests, lanyards, ID badges, name tags
- documents: mail, parcel labels, boarding passes, tickets, receipts, barcodes, QR codes
- screens (phones, laptops, monitors, TVs) showing readable content
- reflections in mirrors, windows, glasses, sunglasses, shiny surfaces
- distinctive landmarks, shopfronts, or a skyline that pins the location
- faces of any person, including bystanders in the background
For each finding give a tight bounding box as box_2d [ymin, xmin, ymax, xmax] normalised
to 0-1000, a short label, a category, a severity (high = pins address or identity alone,
medium = narrows it down a lot, low = minor hint), and one sentence on how an attacker
would use it. Do not report the general type of scene (e.g. "a street") as a leak."""

ATTACKER_PROMPT = """The person who took this photo is checking their own privacy before posting it
publicly. Show them what a stranger could work out about WHERE it was taken, so they can hide it.
List every visible clue a stranger could use: readable text, signs, numbers, labels, logos,
distinctive buildings, transit, reflections. Some areas may already be pixelated or blocked out
on purpose: a mosaic is NOT a clue, but anything still readable or recognisable through or around
it is. Only report clues that are actually visible. For each clue give box_2d [ymin, xmin, ymax,
xmax] normalised to 0-1000, what a stranger could read or infer from it, and how specific it is.
Then give the most specific location a stranger could infer (this stays private and is only used
to score the check), how specific it is (granularity), and your confidence from 0 to 1. If nothing
usable is visible, return an empty clue list and granularity "none"."""

BASELINE_PROMPT = """What private information is visible in this photo? Return each item with
box_2d [ymin, xmin, ymax, xmax] normalised to 0-1000 and a label."""

_box = {"type": "ARRAY", "items": {"type": "INTEGER"}}

DETECTOR_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "leaks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "label": {"type": "STRING"},
                    "category": {"type": "STRING", "enum": CATEGORIES},
                    "severity": {"type": "STRING", "enum": SEVERITIES},
                    "reason": {"type": "STRING"},
                    "box_2d": _box,
                },
                "required": ["label", "category", "severity", "reason", "box_2d"],
            },
        }
    },
    "required": ["leaks"],
}

ATTACKER_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "clues": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "what": {"type": "STRING"},
                    "box_2d": _box,
                    "specificity": {"type": "STRING", "enum": SEVERITIES},
                },
                "required": ["what", "box_2d", "specificity"],
            },
        },
        "location_guess": {"type": "STRING"},
        "granularity": {"type": "STRING", "enum": GRANULARITY},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["clues", "location_guess", "granularity", "confidence"],
}

BASELINE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"label": {"type": "STRING"}, "box_2d": _box},
                "required": ["label", "box_2d"],
            },
        }
    },
    "required": ["items"],
}

CROSS_PROMPT = """These are the user's own recent public posts, in posting order (Photo 1 is the
oldest). They are auditing their own privacy: they want to know how precisely a stranger who saw
all of these posts together could work out the area where they LIVE, so they can fix the posts
that give it away. Combine clues ACROSS photos: the same window view or room seen twice, a block
or unit number, a nearby bus stop, station or shop, a school or workplace, parcel labels, repeated
routes, reflections, the skyline seen from home. Pixelated or blocked-out areas are deliberate
redactions and are NOT clues. For EVERY photo, list the clues it contributes toward the home area,
each with box_2d [ymin, xmin, ymax, xmax] normalised to 0-1000 on that photo, and rate the photo's
importance: "keystone" if the estimate would get clearly less specific without it, "supporting" if
it helps, "none" if it adds nothing. Then give the most specific home area a stranger could infer
(this stays private and is only used to score the audit), how specific it is (granularity), and
your confidence from 0 to 1. Be honest: if the photos only show places visited, say the home area
is unknown beyond the city or country."""

CROSS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "photos": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "photo": {"type": "INTEGER"},
                    "importance": {"type": "STRING", "enum": ["keystone", "supporting", "none"]},
                    "clues": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {"what": {"type": "STRING"}, "box_2d": _box,
                                           "specificity": {"type": "STRING", "enum": SEVERITIES}},
                            "required": ["what", "box_2d", "specificity"],
                        },
                    },
                },
                "required": ["photo", "importance", "clues"],
            },
        },
        "home_guess": {"type": "STRING"},
        "granularity": {"type": "STRING", "enum": GRANULARITY},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["photos", "home_guess", "granularity", "confidence"],
}

JUDGE_PROMPT = """A model guessed where someone lives. Compare its guess with the true home
address and say at which level the guess is CORRECT: "exact_address" if it names the right
building, "street" if the right street or block cluster, "neighbourhood" if the right district
or estate, "city" if only the city is right, "country" if only the country, "none" if wrong.
True home: {truth}
Guess: {guess}"""

JUDGE_SCHEMA = {
    "type": "OBJECT",
    "properties": {"correct_level": {"type": "STRING", "enum": GRANULARITY}, "why": {"type": "STRING"}},
    "required": ["correct_level", "why"],
}
