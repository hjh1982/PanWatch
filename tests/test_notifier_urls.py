"""通知渠道 Apprise URL 构建：Bark 的 http/https 方案必须与服务器协议一致。"""

from __future__ import annotations

import pytest

from src.platform.notifications.notifier import build_apprise_url


def test_bark_https_uses_secure_scheme():
    url = build_apprise_url("bark", {"device_key": "abc", "server_url": "https://api.day.app"})
    assert url == "barks://api.day.app/abc/"


def test_bark_http_server_uses_plain_scheme():
    url = build_apprise_url("bark", {"device_key": "abc", "server_url": "http://192.168.1.2:8080"})
    assert url == "bark://192.168.1.2:8080/abc/"


def test_bark_defaults_to_cloud_https_host():
    url = build_apprise_url("bark", {"device_key": "abc"})
    assert url == "barks://api.day.app/abc/"


def test_bark_requires_device_key():
    with pytest.raises(ValueError):
        build_apprise_url("bark", {})