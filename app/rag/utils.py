"""RAG 相关工具函数。"""
from app.core.logging import get_logger

logger = get_logger(__name__)


def product_filter_expr(product_id: int) -> str:
    """构造 Milvus 的 product_id 过滤表达式。

    product_id 可能来自 LLM 工具参数，故先强制 int 转换，
    避免任意字符串被拼接进 Milvus 表达式造成注入。
    """
    try:
        pid = int(product_id)
    except (TypeError, ValueError) as exc:
        logger.warning(
            "非法的 product_id，已拒绝构造过滤表达式",
            value=repr(product_id),
        )
        raise ValueError("product_id 必须为整数") from exc
    # int(3.14) 会静默截断为 3，这里显式拒绝非整数浮点，避免查错产品
    if isinstance(product_id, float) and product_id != pid:
        logger.warning(
            "非整数的 product_id，已拒绝构造过滤表达式",
            value=repr(product_id),
        )
        raise ValueError("product_id 必须为整数")
    return f"product_id == {pid}"
