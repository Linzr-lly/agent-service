-- ============================================================
-- agent-service 业务表建表脚本（PostgreSQL）
--
-- 用法：
--   psql -h localhost -U insurance -d insurance -f schema.sql
--   或：python scripts/init_db.py（会自动读取 .env 并执行本文件）
--
-- 说明：
--   1. LangGraph checkpointer 表（checkpoints / checkpoint_writes 等）
--      由应用启动时 AsyncPostgresSaver.setup() 自动创建，无需在此定义。
--   2. 字段与 ORM 模型一一对应：
--      users          -> app/modules/auth/models.py
--      products       -> app/modules/product/models.py
--      chat_threads   -> app/modules/chat_thread/models.py
--      parent_chunks  -> app/rag/models.py
--   3. 刻意不建外键约束，与 ORM 模型保持一致（模型中未声明 ForeignKey）。
--   4. 全部使用 IF NOT EXISTS，可重复执行。
-- ============================================================

-- ---------- 用户表 ----------
CREATE TABLE IF NOT EXISTS users (
    id              BIGSERIAL   PRIMARY KEY,
    username        VARCHAR(50) NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- 对应 ORM 的 unique=True, index=True
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username);

-- ---------- 保险产品表 ----------
CREATE TABLE IF NOT EXISTS products (
    id           BIGSERIAL       PRIMARY KEY,
    name         VARCHAR(200)    NOT NULL,
    clause_name  VARCHAR(300)    NOT NULL,
    category     VARCHAR(50)     NOT NULL,
    insurer      VARCHAR(120)    NOT NULL,
    image_url    TEXT,
    description  TEXT,
    min_premium  NUMERIC(14, 2),
    max_premium  NUMERIC(14, 2),
    target_group VARCHAR(300),
    highlights   TEXT[],
    status       VARCHAR(30)     NOT NULL DEFAULT 'active',
    created_at   TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_products_category ON products (category);

-- ---------- 会话表 ----------
CREATE TABLE IF NOT EXISTS chat_threads (
    id         UUID            PRIMARY KEY,
    user_id    BIGINT          NOT NULL,
    title      VARCHAR(200)    NOT NULL DEFAULT '新会话',
    created_at TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
-- list_by_user 按 user_id 查询，建索引
CREATE INDEX IF NOT EXISTS ix_chat_threads_user_id ON chat_threads (user_id);

-- ---------- 父知识块表（子块存在 Milvus） ----------
CREATE TABLE IF NOT EXISTS parent_chunks (
    id           UUID         PRIMARY KEY,
    product_id   BIGINT       NOT NULL,
    clause_name  VARCHAR(300) NOT NULL,
    section_path TEXT[]       NOT NULL DEFAULT '{}',
    content      TEXT         NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
-- delete_by_product_id 按 product_id 删除，建索引
CREATE INDEX IF NOT EXISTS ix_parent_chunks_product_id ON parent_chunks (product_id);
