"""公开报告页路由：凭 token 免登录访问，不挂在 /api 下，不参与响应包装与 JWT 鉴权。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from src.platform.persistence.database import get_db

from .store import get_report

router = APIRouter()


@router.get("/{token}", include_in_schema=False)
def report_page(token: str, db: Session = Depends(get_db)):
    page = get_report(db, token)
    if page is None:
        raise HTTPException(status_code=404, detail="报告不存在或已被删除")
    return HTMLResponse(
        page.html,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
