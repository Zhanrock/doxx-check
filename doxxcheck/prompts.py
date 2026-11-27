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

ATTACKER_PROMPT = """You are an OSINT investigator trying to locate and identify the person
who posted this photo. Use every clue you can. Some areas may be pixelated or blocked out on
purpose: the presence of a mosaic is NOT a clue, but if you can still read or recognise
anything through or around a mosaic, report it. Only report clues you can actually see.
For each clue give box_2d [ymin, xmin, ymax, xmax] normalised to 0-1000, what you can
read or infer from it, and how specific it is. Then give your best guess of the location,
how specific that guess is (granularity), and your confidence from 0 to 1. If you find
nothing usable, return an empty clue list, granularity "none" and your honest guess."""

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
