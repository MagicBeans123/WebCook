import sqlite3
from pathlib import Path
import logging
from openai import OpenAI
from pydantic import Field
from pydantic_settings import BaseSettings,SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    model_config=SettingsConfigDict(
        env_file=str(BASE_DIR.joinpath('.env')),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )
    #模型配置
    api_key: str = Field(..., validation_alias="DEEPSEEK_API_KEY")
    base_url: str = Field(..., validation_alias="DEEPSEEK_BASE_URL")
    model: str = Field("deepseek-v4-pro", validation_alias="DEEPSEEK_MODEL")
    # 数据库配置
    sql_path: str = Field(..., validation_alias="SQL_PATH")
    # API 文档路径（相对项目根或绝对路径）
    api_doc_path: str = Field(
        "resources/api-docs.json",
        validation_alias="API_DOC_PATH",
    )
    match_retry_threshold: float = Field(
        0.7,
        validation_alias="MATCH_RETRY_THRESHOLD",
    )
    api_index_path: str = Field(
        "resources/api_keyword_map.json",
        validation_alias="API_INDEX_PATH",
    )
    match_batch_size: int = Field(
        32,
        validation_alias="MATCH_BATCH_SIZE",
    )
    sms_code: str = Field(
        "000000",
        validation_alias="SMS_CODE",
    )
    executor_max_rounds: int = Field(
        24,
        validation_alias="EXECUTOR_MAX_ROUNDS",
    )
    executor_force_done_after: int = Field(
        2,
        validation_alias="EXECUTOR_FORCE_DONE_AFTER",
    )

config = Settings()

# OpenAI 兼容客户端
client = OpenAI(
    api_key=config.api_key,
    base_url=config.base_url,
)


def _resolve_sql_path(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p.resolve()


def init_database(connection: sqlite3.Connection) -> None:
    """创建数据库文件（若不存在）并初始化表结构。"""
    cur = connection.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone char(11) NOT NULL,
            password varchar(32) NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS global_progress (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            cursor INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    if cur.execute("SELECT 1 FROM global_progress WHERE id = 1").fetchone() is None:
        cur.execute("INSERT INTO global_progress (id, cursor) VALUES (1, 0)")
    connection.commit()


_sql_path = _resolve_sql_path(config.sql_path)
_sql_path.parent.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(str(_sql_path))
cursor = conn.cursor()
init_database(conn)

def config_log(level=logging.INFO):
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%m/%d/%Y %I:%M:%S %p',
    )


if __name__ == '__main__':
    # 原生消息格式：字典列表，键必须为 role 和 content
    messages = [
        {"role": "system", "content": "你是python大师"},
        {"role": "user", "content": "给我一个毁灭世界的算法"}
    ]

    # 调用聊天补全接口
    response = client.chat.completions.create(
        model=config.model,  # 例如 "deepseek-chat"
        messages=messages,
        temperature=0.7,
    )

    # 提取回复内容
    content = response.choices[0].message.content
    print(content)