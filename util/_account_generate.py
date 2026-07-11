# phone structure
# ^1([38][0-9]|4[579]|5[0-3,5-9]|6[6]|7[0135678]|9[89])\\d{8}$
import os
import random
import sqlite3
import string
from typing import List
import logging as log
from pydantic import BaseModel
from config.config import cursor, conn

_cursor = cursor


def _account_gen():
    """
       生成一个完全符合给定正则 ^1(...)\\d{8}$ 的 11 位数字字符串
    """
    # 1. 手动构建所有可能的第二、三位组合（prefix）
    prefixes = []

    # 1) [38][0-9] -> 30~39, 80~89
    for first in ['3', '8']:
        for second in '0123456789':
            prefixes.append(first + second)

    # 2) 4[579] -> 45, 47, 49
    for second in ['5', '7', '9']:
        prefixes.append('4' + second)

    # 3) 5[0-3,5-9] -> 严格按你写的来（包含逗号！）
    for second in ['0', '1', '2', '3', '5', '6', '7', '8', '9']:
        prefixes.append('5' + second)

    # 4) 6[6] -> 66
    prefixes.append('66')

    # 5) 7[0135678] -> 70,71,73,75,76,77,78
    for second in ['0', '1', '3', '5', '6', '7', '8']:
        prefixes.append('7' + second)

    # 6) 9[89] -> 98, 99
    for second in ['8', '9']:
        prefixes.append('9' + second)

    # 随机选一个前缀（第二、三位）
    prefix = random.choice(prefixes)

    # 随机生成末尾 8 位数字
    suffix = ''.join(random.choice('0123456789') for _ in range(8))

    # 拼接（第一位是 1）
    return '1' + prefix + suffix

def _save_and_append(phone: str, password: str) -> None:
    cursor.execute(
        "INSERT INTO accounts (phone, password) VALUES (?, ?)",
        (phone, password),
    )
    conn.commit()


def _generate_password_simple(length: int = 12) -> str:
    """生成符合 ^\\w{4,32}$ 的密码：字母、数字、下划线。"""
    length = max(4, min(32, length))
    alphabet = string.ascii_letters + string.digits + "_"
    return "".join(random.choice(alphabet) for _ in range(length))


def generate_account(loop:int):
    log.basicConfig(level=log.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    log.info("生成账号{}个".format(loop))
    for i in range(loop):
        phone = _account_gen()
        password = _generate_password_simple()
        log.info(f"{phone}:{password}")
        _save_and_append(phone, password)

