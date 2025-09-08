import os
import re
import mysql.connector
from mysql.connector import pooling
from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages.chat import ChatMessage
from datetime import datetime

# 从环境变量读取数据库连接配置，适用于多用户或多实例部署
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "123456")
DB_NAME = os.getenv("DB_NAME", "recipe_ai")
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))

# 初始化全局连接池
pool = pooling.MySQLConnectionPool(
    pool_name="chat_history_pool",
    pool_size=DB_POOL_SIZE,
    host=DB_HOST,
    port=DB_PORT,
    user=DB_USER,
    password=DB_PASS,
    database=DB_NAME,
    charset="utf8mb4"
)

class MySQLChatMessageHistory(BaseChatMessageHistory):
    """
    基于 MySQL 的 ChatMessageHistory 实现
    每个用户使用独立表 chat_history_<user_id>
    """
    def __init__(self, user_id: str):
        safe_id = re.sub(r"[^0-9a-zA-Z_]", "", user_id)
        self.table_name = f"chat_history_{safe_id}"
        self.user_id = safe_id
        self._ensure_table()

    def _get_connection(self):
        return pool.get_connection()

    def _ensure_table(self):
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"""
            CREATE TABLE IF NOT EXISTS `{self.table_name}` (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                role VARCHAR(50) NOT NULL,
                content TEXT NOT NULL,
                created_at DATETIME NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        conn.commit()
        cursor.close()
        conn.close()

    def add_message(self, message: ChatMessage):
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"INSERT INTO `{self.table_name}` (role, content, created_at) VALUES (%s, %s, %s)",
            (message.role, message.content, datetime.utcnow())
        )
        conn.commit()
        cursor.close()
        conn.close()

    def get_messages(self) -> list[ChatMessage]:
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"SELECT role, content FROM `{self.table_name}` ORDER BY created_at ASC"
        )
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        return [ChatMessage(role=row[0], content=row[1]) for row in rows]

    def clear(self) -> None:
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(f"TRUNCATE TABLE `{self.table_name}`")
        conn.commit()
        cursor.close()
        conn.close()

    async def aget_messages(self) -> list[ChatMessage]:
        return self.get_messages()

    async def aclear(self) -> None:
        return self.clear()

# 缓存：每个用户表只实例化一次
user_message_history_store: dict[str, MySQLChatMessageHistory] = {}

def get_user_message_history(user_id: str) -> MySQLChatMessageHistory:
    safe_key = re.sub(r"[^0-9a-zA-Z_]", "", user_id)
    if safe_key not in user_message_history_store:
        print(f"🔄 为新用户 {safe_key} 创建专属聊天表 {safe_key}")
        user_message_history_store[safe_key] = MySQLChatMessageHistory(safe_key)
    return user_message_history_store[safe_key]

# 本地测试
if __name__ == "__main__":
    hist = get_user_message_history("alice123")
    hist.clear()
    hist.add_message(ChatMessage(role="user", content="Hello Alice"))
    hist.add_message(ChatMessage(role="assistant", content="Hi Alice"))
    print(hist.get_messages())
