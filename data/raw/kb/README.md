# 知识库源文件目录

`RAGPipeline._parse_and_optimize()` 从本目录读取条款文件：

```python
file_path = Path(APP_ROOT / "data" / "raw" / "kb" / product.clause_name)
```

即 `products.clause_name` 字段填写本目录下的文件名。

## 目录内容

| 文件 | 说明 |
|------|------|
| `demo-critical-illness.md` | 虚构重疾险条款样例，多级标题结构，可直接用于切分演示 |
| `demo-medical.md` | 虚构百万医疗险条款样例 |

> 两份文件均为**虚构脱敏演示数据**，不含任何真实商业条款。

## 两种导入方式

### 方式一：完整链路（需要 MinerU + Ollama + Milvus）

在生产/完整演示链路中，本目录应放入**保险条款 PDF**，`products.clause_name` 填写 PDF 文件名。
调用 `RAGPipeline.ingest(product)` 会依次执行：MinerU 解析 PDF → LLM 优化 Markdown → 父子块切分 → 子块入 Milvus、父块入 PostgreSQL。

### 方式二：离线演示（推荐先跑通这一步）

仓库自带的 `.md` 样例无需 MinerU token 和 LLM，可直接走切分与入库链路：

```bash
python scripts/ingest_demo.py --parents-only   # 只切父块并写入 PostgreSQL，无需外部向量服务
python scripts/ingest_demo.py                  # 完整导入：父块入 PG + 子块入 Milvus（需 Ollama + Milvus）
```

脚本复用了 `RAGPipeline` 中完全相同的切分器配置（MarkdownHeaderTextSplitter + RecursiveCharacterTextSplitter），
因此离线导入的结果与生产链路一致，可用于验证父子块切分逻辑。

## 替换自己的条款

1. 把脱敏后的 PDF 放到本目录；
2. 在 `seed.sql` 中添加一条产品记录，`clause_name` 填 PDF 文件名；
3. 执行 `python scripts/init_db.py` 灌入产品数据；
4. 在装好依赖的环境里调用 `RAGPipeline.ingest(product)` 完成入库。
