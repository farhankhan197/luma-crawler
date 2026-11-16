"""
crawler/parsers/next_data.py
-----------------------------
Extract the __NEXT_DATA__ JSON blob from a Luma HTML page using BeautifulSoup.
This is the primary data source; it survives HTML redesigns.
"""
from __future__ import annotations
import json
import logging

from bs4 import BeautifulSoup, NavigableString, Tag

logger = logging.getLogger(__name__)


def extract_next_data(html: str) -> dict:
    """
    Parse a Luma HTML response and return the parsed __NEXT_DATA__ JSON.

    Returns an empty dict if the script tag is absent or JSON is invalid.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
        tag = soup.find("script", id="__NEXT_DATA__")
        if tag and tag.string:
            return json.loads(tag.string)
    except Exception as exc:
        logger.warning("Failed to extract __NEXT_DATA__: %s", exc)
    return {}


def extract_open_graph(html: str) -> dict:
    """
    Fallback: extract Open Graph meta tags from HTML.
    Returns a dict of og:key -> value.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
        og = {}
        for tag in soup.find_all("meta", property=lambda p: p and p.startswith("og:")):
            key = tag.get("property", "")[3:]  # strip 'og:'
            og[key] = tag.get("content", "")
        description_tag = soup.find("meta", attrs={"name": "description"})
        if description_tag and description_tag.get("content") and not og.get("description"):
            og["description"] = description_tag["content"]
        return og
    except Exception as exc:
        logger.warning("Failed to extract Open Graph tags: %s", exc)
    return {}


def extract_spark_description(html: str) -> str:
    """Extract the complete formatted event description from Luma's page body."""
    try:
        soup = BeautifulSoup(html, "lxml")
        container = soup.select_one("div.spark-content[dir='auto']") or soup.select_one(".spark-content")
        if not container:
            return ""

        def inline_text(node):
            if isinstance(node, NavigableString):
                return str(node)
            if not isinstance(node, Tag):
                return ""
            if node.name == "br":
                return "\n"
            return "".join(inline_text(child) for child in node.children)

        def render(node):
            if isinstance(node, NavigableString):
                return str(node)
            if not isinstance(node, Tag):
                return ""
            if node.name in {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}:
                return inline_text(node).strip() + "\n\n"
            if node.name in {"ul", "ol"}:
                items = []
                for item in node.find_all("li", recursive=False):
                    text = inline_text(item).strip()
                    if text:
                        items.append(f"• {text}")
                return "\n".join(items) + ("\n\n" if items else "")
            if node.name == "li":
                text = inline_text(node).strip()
                return f"• {text}\n" if text else ""
            if node.name in {"br", "hr"}:
                return "\n"
            return "".join(render(child) for child in node.children)

        text = render(container).replace("\u200b", "").replace("\ufeff", "")
        lines = [line.rstrip() for line in text.splitlines()]
        cleaned = []
        blank_pending = False
        for line in lines:
            line = line.strip()
            if line:
                if blank_pending and cleaned:
                    cleaned.append("")
                cleaned.append(line)
                blank_pending = False
            else:
                blank_pending = True
        return "\n".join(cleaned).strip()
    except Exception as exc:
        logger.warning("Failed to extract Luma spark-content description: %s", exc)
        return ""


def extract_ld_json(html: str) -> list[dict]:
    """
    Fallback: extract all application/ld+json blocks from HTML.
    Returns a list of parsed JSON-LD dicts.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
        results = []
        for tag in soup.find_all("script", type="application/ld+json"):
            if tag.string:
                try:
                    results.append(json.loads(tag.string))
                except json.JSONDecodeError:
                    pass
        return results
    except Exception as exc:
        logger.warning("Failed to extract ld+json: %s", exc)
    return []


def observe_paths(data: dict, prefix: str = "") -> list[str]:
    """
    Recursively yield dot-separated paths for every key in a nested dict.
    Used by SchemaObservation tracking.
    """
    paths = []
    if isinstance(data, dict):
        for key, value in data.items():
            full_path = f"{prefix}.{key}" if prefix else key
            paths.append(full_path)
            if isinstance(value, (dict, list)):
                paths.extend(observe_paths(value, full_path))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                paths.extend(observe_paths(item, prefix))
    return paths
