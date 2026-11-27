"""Bark 渠道直连发送：不走 apprise，超长正文由 bark.send 截断。"""

from __future__ import annotations

import asyncio

import pytest

from src.platform.notifications import notifier


def _manager_with_bark(config):
    manager = notifier.NotifierManager()
    manager.add_channel("bark", config)
    return manager


def test_bark_channel_registers_direct_sender(monkeypatch):
    calls = {}

    async def fake_send(key, title, body, **kwargs):
        calls.update(key=key, title=title, body=body, server=kwargs.get("server"))
        return {"success": True}

    monkeypatch.setattr(notifier.bark, "send", fake_send)
    config = {"device_key": "abc", "server_url": "https://api.day.app"}
    manager = _manager_with_bark(config)

    assert manager._custom_channels == [("bark", config)]
    asyncio.run(manager._send_custom("bark", config, "公告摘要 1 天", "正文"))

    assert calls == {
        "key": "abc",
        "title": "公告摘要 1 天",
        "body": "正文",
        "server": "https://api.day.app",
    }


def test_bark_channel_surfaces_delivery_error(monkeypatch):
    async def fake_send(*args, **kwargs):
        return {"success": False, "error": "Bark 返回 413"}

    monkeypatch.setattr(notifier.bark, "send", fake_send)
    manager = _manager_with_bark({"device_key": "abc"})

    with pytest.raises(ValueError, match="413"):
        asyncio.run(manager._send_bark({"device_key": "abc"}, "t", "b"))
