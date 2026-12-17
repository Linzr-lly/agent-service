"""一键初始化业务数据库：建表 + 灌种子数据 + 创建演示用户。

用法：
    python scripts/init_db.py

只依赖项目已有依赖 psycopg[binary] 与 pwdlib[argon2]，
不需要配置 LLM / Milvus / MinerU，只需数据库连接信息。
配置读取优先级：环境变量 > 项目根目录 .env > 默认值。
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import psycopg
from pwdlib import PasswordHash

ROOT = Path(__file__).resolve().parents[1]

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "Demo@123456"


def _load_env(path: Path) -> dict[str, str]:
    """极简 .env 解析：只读取 KEY=VALUE，忽略注释与空行。"""
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


_env = _load_env(ROOT / ".env")


def _cfg(name: str, default: str = "") -> str:
    return os.environ.get(name) or _env.get(name, default)


DB_HOST = _cfg("DB_HOST", "localhost")
DB_PORT = _cfg("DB_PORT", "5432")
DB_NAME = _cfg("DB_NAME", "insurance")
DB_USER = _cfg("DB_USER", "insurance")
DB_PASSWORD = _cfg("DB_PASSWORD", "")


def _execute_sql_file(cursor, path: Path) -> None:
    """按分号拆分执行 SQL 文件，跳过纯注释片段，兼容 psycopg 的语句准备机制。"""
    sql = path.read_text(encoding="utf-8")
    for statement in sql.split(";"):
        statement = statement.strip()
        if not statement:
            continue
        # 去掉片段开头的注释行后若为空，则说明这段只有注释
        body = "\n".join(
            line for line in statement.splitlines()
            if not line.strip().startswith("--")
        ).strip()
        if not body:
            continue
        cursor.execute(statement)


def main() -> None:
    if not DB_PASSWORD:
        raise SystemExit("错误：未配置 DB_PASSWORD，请在 .env 中设置或导出环境变量。")

    dsn = (
        f"postgresql://{quote(DB_USER)}:{quote(DB_PASSWORD)}"
        f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    print(f"[1/4] 连接数据库 {DB_HOST}:{DB_PORT}/{DB_NAME} ...")

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            print("[2/4] 执行 schema.sql 建表 ...")
            _execute_sql_file(cur, ROOT / "schema.sql")

            print("[3/4] 执行 seed.sql 灌入示例产品 ...")
            _execute_sql_file(cur, ROOT / "seed.sql")

            print("[4/4] 创建演示用户（密码用 Argon2 哈希）...")
            hashed = PasswordHash.recommended().hash(DEMO_PASSWORD)
            cur.execute(
                """
                INSERT INTO users (username, hashed_password)
                VALUES (%s, %s)
                ON CONFLICT (username) DO NOTHING
                """,
                (DEMO_USERNAME, hashed),
            )

            cur.execute("SELECT COUNT(*) FROM products")
            product_count = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM users WHERE username = %s", (DEMO_USERNAME,))
            user_exists = cur.fetchone()[0] == 1

    print("\n初始化完成 ✅")
    print(f"  产品数量：{product_count}")
    if user_exists:
        print(f"  演示用户：{DEMO_USERNAME} / {DEMO_PASSWORD}（若用户已存在则密码未被覆盖）")
    else:
        print(f"  演示用户：{DEMO_USERNAME} / {DEMO_PASSWORD}")
    print("\n下一步：python scripts/ingest_demo.py --parents-only 导入知识库样例")


if __name__ == "__main__":
    main()
