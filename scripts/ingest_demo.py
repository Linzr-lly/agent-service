"""把 data/raw/kb/ 下的 Markdown 样例导入 RAG 知识库。

与 RAGPipeline.ingest() 的区别：直接读取 .md 文件，跳过 MinerU PDF 解析与 LLM 优化，
但复用完全相同的切分器配置，便于在没有 MinerU token 的环境验证父子块切分与入库链路。

用法：
    python scripts/ingest_demo.py --parents-only   # 父块写入 PostgreSQL，无需 Ollama / Milvus
    python scripts/ingest_demo.py                  # 父块入 PG + 子块入 Milvus（需 Ollama + Milvus）
"""
from __future__ import annotations

import argparse
import asyncio
from uuid import uuid4

from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import APP_ROOT, settings
from app.core.logging import get_logger
from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository
from app.rag.utils import product_filter_expr

logger = get_logger(__name__)

# 与 app/rag/pipeline.py 中完全一致的切分器配置
_MARKDOWN_SPLITTER = MarkdownHeaderTextSplitter(
    headers_to_split_on=[
        ("#", "h1"),
        ("##", "h2"),
        ("###", "h3"),
        ("####", "h4"),
    ],
    strip_headers=True,
)
_CHILD_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=50,
    separators=["\n\n", "\n", "。", "；", ";", "，", ","],
    keep_separator="end",
)


def build_chunks(markdown: str, product: Product) -> tuple[list[ParentChunk], list[Document]]:
    """按 Markdown 标题切父块，再切子块；逻辑与 RAGPipeline._chunk 一致。"""
    sections = _MARKDOWN_SPLITTER.split_text(markdown)
    parents: list[ParentChunk] = []
    children: list[Document] = []

    for section in sections:
        section_path = list(section.metadata.values())
        parent = ParentChunk(
            id=uuid4(),
            product_id=product.id,
            clause_name=product.clause_name,
            section_path=section_path,
            content=section.page_content,
        )
        parents.append(parent)

        section.metadata = {
            "product_id": product.id,
            "parent_id": str(parent.id),
        }
        child_docs = _CHILD_SPLITTER.split_documents([section])
        section_header = "\n".join(section_path) + "\n"
        for child in child_docs:
            child.page_content = section_header + child.page_content
        children.extend(child_docs)

    return parents, children


async def _save_parents(product_id: int, parents: list[ParentChunk]) -> None:
    async with AsyncSessionFactory() as session:
        async with session.begin():
            repository = ParentChunkRepository(session)
            await repository.delete_by_product_id(product_id)
            repository.add_all(parents)


def _save_children(product_id: int, children: list[Document]) -> None:
    """子块写入 Milvus；向量库配置与 app/rag/__init__.py 保持一致。"""
    from langchain_milvus import BM25BuiltInFunction, Milvus
    from langchain_ollama import OllamaEmbeddings

    embeddings = OllamaEmbeddings(
        model="qwen3-embedding:0.6b",
        dimensions=1024,
    )
    store = Milvus(
        embedding_function=embeddings,
        collection_name="insurance_collection",
        builtin_function=BM25BuiltInFunction(analyzer_params={"type": "chinese"}),
        vector_field=["dense", "sparse"],
        connection_args={"uri": settings.rag.milvus_url},
        auto_id=True,
    )
    if store.client.has_collection(store.collection_name):
        # 统一走带 int() 强转的表达式构造，杜绝注入
        store.delete(expr=product_filter_expr(product_id))
    store.add_documents(children)
    store.client.close()


async def _load_products(session: AsyncSession) -> list[Product]:
    result = await session.scalars(
        select(Product).where(Product.status == "active").order_by(Product.id)
    )
    return list(result.all())


async def run(parents_only: bool) -> None:
    async with AsyncSessionFactory() as session:
        products = await _load_products(session)

    if not products:
        raise SystemExit("没有产品数据，请先执行 python scripts/init_db.py")

    total_parents = 0
    total_children = 0
    seen_files: set[str] = set()

    for product in products:
        kb_file = APP_ROOT / "data" / "raw" / "kb" / product.clause_name
        if not kb_file.exists():
            print(f"[跳过] 产品 {product.id}：找不到知识文件 {kb_file}")
            continue

        # 多个产品可能共用同一份条款，避免重复打印与重复入库
        if product.clause_name in seen_files:
            print(f"[跳过] 产品 {product.id}：条款 {product.clause_name} 已导入")
            continue
        seen_files.add(product.clause_name)

        markdown = kb_file.read_text(encoding="utf-8")
        parents, children = build_chunks(markdown, product)

        await _save_parents(product.id, parents)
        if not parents_only:
            _save_children(product.id, children)

        print(
            f"[完成] 产品 {product.id} {product.name}："
            f"父块 {len(parents)}，子块 {len(children)}"
        )
        total_parents += len(parents)
        total_children += len(children)

    print(f"\n导入完成 ✅ 共 {total_parents} 个父块", end="")
    if not parents_only:
        print(f"、{total_children} 个子块")
    else:
        print("（--parents-only 模式，未导入子块到 Milvus）")


def main() -> None:
    parser = argparse.ArgumentParser(description="导入 KB 样例到 RAG 知识库")
    parser.add_argument(
        "--parents-only",
        action="store_true",
        help="只把父块写入 PostgreSQL，不连接 Ollama / Milvus",
    )
    args = parser.parse_args()
    asyncio.run(run(args.parents_only))


if __name__ == "__main__":
    main()
