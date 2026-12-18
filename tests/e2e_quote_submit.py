# -*- coding: utf-8 -*-
"""报价摘要提交接口真实联调：SQLite 内存库 + 真实 SQLAlchemy 写入 + httpx ASGI。

不连 PostgreSQL（本地无服务），但 repository/service/router/pydantic 校验
全部为真实代码，仅把 AsyncSession 指向内存 SQLite，验证数据确实落库。
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 注入必填配置，避免 import 阶段 Settings 校验失败
os.environ.setdefault("APP_NAME", "smoke")
os.environ.setdefault("DB_PASSWORD", "smoke")
os.environ.setdefault("SECRET_KEY", "smoke-key-long-enough-for-hs256-algorithm-test")
os.environ.setdefault("DEEPSEEK_API_KEY", "smoke")
os.environ.setdefault("MINERU_TOKEN", "smoke")

ok, fail = 0, []


def check(name, cond, extra=""):
    global ok
    if cond:
        ok += 1
        print(f"  PASS {name}")
    else:
        fail.append(name)
        print(f"  FAIL {name} {extra}")


async def main():
    import httpx
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from sqlalchemy import select, func

    from app.common.models import Base
    from app.modules.quote.models import QuoteSubmission
    from app.modules.quote import service as quote_service
    from app.modules.quote.router import router as quote_router
    from app.infra.database import get_session
    from fastapi import FastAPI

    # 真实内存库 + 真实建表
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

    async def override_session():
        async with SessionLocal() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    app = FastAPI()
    app.include_router(quote_router)
    app.dependency_overrides[get_session] = override_session

    # 限速窗口与前端联调冲突时调高：默认 10/min，这里测 3 次成功 + 1 次限速
    quote_service.RATE_LIMIT = 3

    transport = httpx.ASGITransport(app=app)
    base_payload = {
        "coverage_type": "home",
        "zip_code": "97201",
        "language": "en",
        "answers": {"propertyType": "Single-family home", "yearBuilt": "2015 or newer", "priority": "Not sure"},
        "summary_text": "Coverage path: Home\nZIP: 97201\nThis is a demo summary.",
    }

    print("=== 1. 成功提交（英文）===")
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/v1/quote-submissions", json=base_payload)
    check("HTTP 201", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
    data = r.json()
    check("返回 reference", data.get("reference", "").startswith("QS-"), data)
    check("回显 coverage_type", data.get("coverage_type") == "home")
    check("英文回执文案", "bound" in data.get("message", ""))
    check("不回显摘要正文", "demo summary" not in r.text)

    print("\n=== 2. 数据真实落库（SQLite）===")
    async with SessionLocal() as s:
        row = (await s.execute(select(QuoteSubmission).where(QuoteSubmission.reference == data["reference"]))).scalar_one_or_none()
    check("记录已写入", row is not None)
    check("字段落库正确", row and row.coverage_type == "home" and row.zip_code == "97201" and row.language == "en")
    check("answers 存为结构化 JSON", row and row.answer_json.get("propertyType") == "Single-family home")
    check("摘要文本落库", row and "demo summary" in row.summary_text)

    print("\n=== 3. 中文提交 ===")
    zh_payload = {**base_payload, "language": "zh", "summary_text": "保障路径: 房屋\n邮编: 97201\n演示摘要。"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r2 = await client.post("/api/v1/quote-submissions", json=zh_payload)
    check("中文提交 201", r2.status_code == 201, r2.text[:200])
    check("中文回执文案", "不构成报价" in r2.json().get("message", ""))

    print("\n=== 4. 校验与安全 ===")
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 敏感字段夹带
        r3 = await client.post("/api/v1/quote-submissions", json={**base_payload, "email": "a@b.com", "phone": "13800138000"})
        check("拒绝夹带邮箱/电话 (422)", r3.status_code == 422, r3.text[:200])
        # 非法枚举
        r4 = await client.post("/api/v1/quote-submissions", json={**base_payload, "coverage_type": "hack"})
        check("拒绝非法 coverage_type (422)", r4.status_code == 422)
        # 注入式 zip
        r5 = await client.post("/api/v1/quote-submissions", json={**base_payload, "zip_code": "97201'; DROP TABLE--"})
        check("拒绝注入式 zip (422)", r5.status_code == 422)
        # 超长摘要
        r6 = await client.post("/api/v1/quote-submissions", json={**base_payload, "summary_text": "x" * 9000})
        check("拒绝超长摘要 (422)", r6.status_code == 422)
        # 空摘要
        r7 = await client.post("/api/v1/quote-submissions", json={**base_payload, "summary_text": "   "})
        check("拒绝空摘要 (422)", r7.status_code == 422)

    print("\n=== 5. 速率限制 ===")
    # 已成功 2 次（en+zh），限速=3，再成功 1 次，第 4 次应 429
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r8 = await client.post("/api/v1/quote-submissions", json=base_payload)
        check("第 3 次提交成功", r8.status_code == 201, r8.text[:200])
        r9 = await client.post("/api/v1/quote-submissions", json=base_payload)
        check("第 4 次触发 429", r9.status_code == 429, r9.text[:200])

    print("\n=== 6. 落库计数 ===")
    async with SessionLocal() as s:
        count = (await s.execute(select(func.count()).select_from(QuoteSubmission))).scalar()
    check("仅 3 条有效记录落库", count == 3, f"count={count}")

    await engine.dispose()
    print(f"\nRESULT {ok}/{ok + len(fail)}")
    if fail:
        print("FAILED:", fail)
        return 1
    print("QUOTE_SUBMIT_E2E_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
