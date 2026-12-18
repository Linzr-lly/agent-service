# -*- coding: utf-8 -*-
"""联调用的后端服务：复用真实 quote 模块（schemas/service/router/models），
仅把数据库换成 SQLite 文件库——本地无 PostgreSQL 时的等价运行环境。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("APP_NAME", "quote-link")
os.environ.setdefault("DB_PASSWORD", "smoke")
os.environ.setdefault("SECRET_KEY", "smoke-key-long-enough-for-hs256-algorithm-test")
os.environ.setdefault("DEEPSEEK_API_KEY", "smoke")
os.environ.setdefault("MINERU_TOKEN", "smoke")

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.common.models import Base
from app.infra.database import get_session
from app.modules.quote.router import router as quote_router

DB_PATH = ROOT / "tests" / "quote_link.db"
engine = create_async_engine(f"sqlite+aiosqlite:///{DB_PATH}")
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


async def override_session():
    async with SessionLocal() as s:
        try:
            yield s
            await s.commit()
        except Exception:
            await s.rollback()
            raise


app = FastAPI(title="quote-link")
app.include_router(quote_router)
app.dependency_overrides[get_session] = override_session
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


if __name__ == "__main__":
    print(f"QUOTE_BACKEND_READY db={DB_PATH}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8001, log_level="warning")
