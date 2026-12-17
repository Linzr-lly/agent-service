"""向 SSE 流发送自定义事件的统一出口。

LangGraph 的 get_stream_writer() 只在流式执行上下文中有效；
直接将节点函数用于普通 ainvoke / 单元测试时并不存在该上下文。
这里统一兜底，让节点逻辑在非流式场景下也能安全运行。
"""
from langgraph.config import get_stream_writer

from app.core.logging import get_logger

logger = get_logger(__name__)


def emit_event(payload: dict) -> bool:
    """发送一条自定义流事件；成功返回 True，非流式上下文返回 False。"""
    try:
        writer = get_stream_writer()
    except RuntimeError:
        logger.debug("当前不在流式上下文中，跳过自定义事件")
        return False
    writer(payload)
    return True
