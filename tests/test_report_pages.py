"""公开报告页：免登录访问、404、HTML 转义。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import src.platform.persistence.models  # noqa: F401 注册 ORM 模型
from src.platform.persistence.database import Base, get_db
from src.platform.reports import create_report, render_report_document


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'reports.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    session = sessions()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def client(db):
    from src.bootstrap.application import app

    app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_report_page_opens_without_login(client, db):
    """凭 token 直接打开，不带 Authorization 也返回网页。"""
    html = render_report_document(
        kicker="PanWatch · 公告摘要",
        title="公告摘要 2026-12-10",
        callout=[{"text": "市场公告速览", "class": "lead"}],
        sections=[{
            "heading": "持仓股公告（1）",
            "table": {"headers": ["公司", "公告"], "rows": [[{"text": "平安银行"}, {"text": "公告标题"}]]},
        }],
        footer="PanWatch 自动生成",
    )
    token = create_report(db, kind="announcement_digest", title="公告摘要", html=html)
    db.commit()

    response = client.get(f"/reports/{token}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "持仓股公告（1）" in response.text and "公告标题" in response.text


def test_unknown_report_token_returns_404(client):
    assert client.get("/reports/not-a-real-token").status_code == 404


def test_report_content_is_escaped(client, db):
    """标题等外部文本必须转义，不能注入脚本。"""
    html = render_report_document(
        kicker="PanWatch", title="<script>alert(1)</script>",
        callout=[], sections=[], footer="f",
    )
    token = create_report(db, kind="announcement_digest", title="x", html=html)
    db.commit()

    text = client.get(f"/reports/{token}").text
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;" in text


def test_report_links_reject_non_http_schemes(client, db):
    """公告标题链接仅允许 http(s)，阻断 javascript: 等注入。"""
    html = render_report_document(
        kicker="PanWatch", title="t",
        callout=[],
        sections=[{
            "heading": "x",
            "table": {"headers": ["公司", "公告"], "rows": [[
                {"text": "公司"},
                {"text": "标题", "url": "javascript:alert(1)"},
            ]]},
        }],
        footer="f",
    )
    token = create_report(db, kind="announcement_digest", title="x", html=html)
    db.commit()
    text = client.get(f"/reports/{token}").text
    assert "javascript:" not in text
    assert "标题" in text
