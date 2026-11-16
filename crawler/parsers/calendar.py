"""
crawler/parsers/calendar.py
---------------------------
Calendar pages are parsed via the host parser (parse_calendar function).
This module re-exports it for explicit import paths.
"""
from .host import parse_calendar  # noqa: F401

__all__ = ["parse_calendar"]
