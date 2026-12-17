"""RAG 组件装配入口。

重要：本模块在 import 阶段**不初始化任何重资源**（Ollama 嵌入模型、Milvus 客户端、
LLM、MinerU）。所有组件改为首次使用时懒加载，因此：

- import 本模块不需要外部服务可用，便于单元测试与冷启动；
- 外部服务缺失时只影响实际检索，不影响整个应用启动。

调用方请使用 get_retriever() / get_pipeline()，不要再直接访问模块级实例。
"""
import threading

from langchain_milvus import BM25BuiltInFunction, Milvus
from langchain_ollama import OllamaEmbeddings

from app.core.config import settings
from app.core.logging import get_logger
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import ParentChunkRetriever

logger = get_logger(__name__)

# 单例缓存；初始为 None，首次调用时创建
_embeddings: OllamaEmbeddings | None = None
_vector_store: Milvus | None = None
_pipeline: RAGPipeline | None = None
_retriever: ParentChunkRetriever | None = None

# 可重入锁：允许 get_pipeline 持锁期间调用 _get_vector_store，避免自锁死锁
_lock = threading.RLock()


def _get_vector_store() -> Milvus:
    """懒加载向量模型与 Milvus 客户端。"""
    global _embeddings, _vector_store
    if _vector_store is None:
        with _lock:
            if _vector_store is None:
                logger.info("初始化 RAG 向量组件...")
                _embeddings = OllamaEmbeddings(
                    model="qwen3-embedding:0.6b",
                    dimensions=1024,
                )
                _vector_store = Milvus(
                    embedding_function=_embeddings,
                    collection_name="insurance_collection",
                    builtin_function=BM25BuiltInFunction(
                        analyzer_params={"type": "chinese"}
                    ),
                    vector_field=["dense", "sparse"],
                    connection_args={"uri": settings.rag.milvus_url},
                    auto_id=True,
                )
    return _vector_store


def get_pipeline() -> RAGPipeline:
    """懒加载 RAG Pipeline（内含 MinerU 与 LLM 初始化）。"""
    global _pipeline
    if _pipeline is None:
        with _lock:
            if _pipeline is None:
                _pipeline = RAGPipeline(_get_vector_store())
    return _pipeline


def get_retriever() -> ParentChunkRetriever:
    """懒加载条款检索器。"""
    global _retriever
    if _retriever is None:
        with _lock:
            if _retriever is None:
                _retriever = ParentChunkRetriever(_get_vector_store())
    return _retriever


def close_rag() -> None:
    """关闭已初始化的 RAG 资源；未初始化时安全返回。"""
    global _embeddings, _vector_store, _pipeline, _retriever
    with _lock:
        if _pipeline is not None:
            _pipeline.close()
            _pipeline = None
        if _vector_store is not None:
            _vector_store.client.close()
            _vector_store = None
        _retriever = None
        _embeddings = None
    logger.info("RAG 资源已关闭")


__all__ = ["get_pipeline", "get_retriever", "close_rag"]
