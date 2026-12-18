import uvicorn
from contextlib import asynccontextmanager
from app.core.config import settings
from app.core.logging import get_logger, configure_logging
from app.infra.checkpointer import init_checkpointer, close_checkpointer
from app.modules.product.router import router as product_router
from app.modules.auth.router import router as auth_router
from app.infra.database import check_database, close_database
from app.modules.chat_thread.router import router as chat_thread_router
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import sys
from app.core.exceptions import ApplicationError#获取日志对象
from app.agents.insurance_advisor import init_insurance_agent
from app.modules.chat.router import router as chat_router
from app.modules.quote.router import router as quote_router
from app.agents.orchestrator import init_orchestrator_agent


configure_logging(settings.logging.level)
logger = get_logger(__name__)


# 生命周期管理（预留）
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"【{settings.app.name}】应用启动中...")
    from app.infra.database import check_database, close_database
    from app.rag import close_rag  # 懒加载模块：此处导入不触发初始化，无资源时关闭也安全
    try:
        # 1.检查业务数据库连接
        await check_database()
        # 2.初始化Checkpointer
        checkpointer = await init_checkpointer()
        # 3.初始化保险顾问Agent
        app.state.agent = init_orchestrator_agent(checkpointer)
        yield
    finally:
        logger.info("应用关闭中... ")
        # 4.关闭RAG资源
        close_rag()
        # 5.关闭Checkpointer连接池
        await close_checkpointer()
        # 6.关闭SQLAlchemy连接池
        await close_database()
#创建FastAPI实例
app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)
app.include_router(product_router)

app.include_router(auth_router)

app.include_router(chat_router)

app.include_router(chat_thread_router)

app.include_router(quote_router)

# 静态报价站跨域提交：只放行白名单来源，不携带凭据
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.app.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)




@app.exception_handler(ApplicationError)
async def handle_application_error(
    request: Request,
    exc: ApplicationError, # 捕获到的异常（这里用自定义异常基类捕获，所有业务异常都会匹配到）
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code, # 异常中自带status
        content={
            "code": exc.code,        # 异常中自带code
            "message": exc.message,  # 异常中自带message
        },
    )
#主程序运行
if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        loop= "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
    )

#**先定义 `lifespan` 函数 → 再 `FastAPI(lifespan=lifespan)`。** 顺序反了必报 `NameError`。改完重启即可。