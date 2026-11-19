"""Tests for BlockDetectorMiddleware JSON vs HTML challenge detection (Spec 007A)."""

import json
from unittest.mock import MagicMock
import pytest
from scrapy.http import Request, Response
from scrapy.exceptions import IgnoreRequest

from crawler.middlewares import BlockDetectorMiddleware


@pytest.fixture
def mock_crawler():
    crawler = MagicMock()
    spider = MagicMock()
    spider.name = "luma"
    spider.crawl_run_id = None
    crawler.spider = spider
    return crawler


def test_block_detector_ignores_challenge_words_inside_valid_json(mock_crawler):
    """Valid JSON payloads containing challenge words (like captcha32 youtube_handle) are NOT blocked."""
    mw = BlockDetectorMiddleware(mock_crawler)
    req = Request(url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-test&period=past")

    # Real payload structure from Luma with youtube_handle: captcha32 and cloudflare in text
    payload = {
        "entries": [
            {
                "api_id": "calev-123",
                "event": {
                    "name": "ClawMax.ai Build Night San Francisco",
                    "description": "Hosted behind Cloudflare with DDoS-Guard protection",
                },
                "hosts": [
                    {
                        "api_id": "usr-test-1",
                        "username": "hidoba",
                        "youtube_handle": "captcha32",
                        "bio": "Please enable javascript to view my channel",
                    }
                ],
            }
        ]
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {b"Content-Type": b"application/json; charset=utf-8"}
    resp = Response(url=req.url, status=200, headers=headers, body=body, request=req)

    result = mw.process_response(req, resp, mock_crawler.spider)

    assert result is resp
    assert mw._consecutive_blocks == 0


def test_block_detector_trips_on_html_challenge_page(mock_crawler, monkeypatch):
    """Real HTML challenge pages containing captcha or cloudflare DO trip the block detector."""
    monkeypatch.setattr("time.sleep", lambda _: None)
    mw = BlockDetectorMiddleware(mock_crawler)
    req = Request(url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-test&period=past")

    html_body = b"""<!DOCTYPE html>
<html>
<head><title>Just a moment... Attention Required! | Cloudflare</title></head>
<body>
  <h1>Checking your browser before accessing luma.com</h1>
  <div id="captcha">Please solve the captcha verification challenge below</div>
</body>
</html>"""
    headers = {b"Content-Type": b"text/html; charset=UTF-8"}
    resp = Response(url=req.url, status=200, headers=headers, body=html_body, request=req)

    # Calling process_response should detect the challenge page and call _handle_block
    with pytest.raises(IgnoreRequest, match="challenge page detected"):
        mw.process_response(req, resp, mock_crawler.spider)

    assert mw._consecutive_blocks == 1
