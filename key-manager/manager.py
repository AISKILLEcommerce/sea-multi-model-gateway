"""
Key 库存管理器
功能：
1. 记录每个 Key 的采购信息（来源、价格、额度）
2. 定时检查 Key 使用情况（通过 new-api API）
3. 额度不足时发送 Telegram 告警
4. 生成每日成本报告
"""

import json
import os
import sqlite3
import time
from datetime import datetime, date
from pathlib import Path

import httpx
import schedule

NEWAPI_BASE_URL = os.getenv("NEWAPI_BASE_URL", "http://localhost:3000")
NEWAPI_ADMIN_TOKEN = os.getenv("NEWAPI_ADMIN_TOKEN", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "3600"))

DB_PATH = Path("/app/data/inventory.db")


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS key_inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_name TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            purchase_price_cny REAL NOT NULL,
            purchase_date TEXT NOT NULL,
            total_quota INTEGER NOT NULL,
            used_quota INTEGER DEFAULT 0,
            quota_type TEXT DEFAULT 'calls',
            status TEXT DEFAULT 'active',
            source TEXT,
            newapi_channel_id INTEGER,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            total_requests INTEGER DEFAULT 0,
            total_cost_cny REAL DEFAULT 0,
            total_revenue_usd REAL DEFAULT 0,
            cache_hit_rate REAL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def send_telegram(message: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[ALERT] {message}")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        httpx.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
        }, timeout=10)
    except Exception as e:
        print(f"Telegram send failed: {e}")


def get_channels_from_newapi() -> list:
    """从 new-api 获取所有渠道信息"""
    if not NEWAPI_ADMIN_TOKEN:
        print("No admin token, skipping new-api check")
        return []

    try:
        resp = httpx.get(
            f"{NEWAPI_BASE_URL}/api/channel/",
            headers={"Authorization": f"Bearer {NEWAPI_ADMIN_TOKEN}"},
            params={"p": 0, "page_size": 100},
            timeout=10,
        )
        data = resp.json()
        if data.get("success"):
            return data.get("data", [])
    except Exception as e:
        print(f"Failed to fetch channels: {e}")
    return []


def check_key_health():
    """检查所有 Key 的健康状态和额度"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    keys = conn.execute("SELECT * FROM key_inventory WHERE status = 'active'").fetchall()

    alerts = []

    for key in keys:
        remaining = key["total_quota"] - key["used_quota"]
        usage_pct = key["used_quota"] / key["total_quota"] * 100 if key["total_quota"] > 0 else 100

        if usage_pct >= 95:
            conn.execute(
                "UPDATE key_inventory SET status = 'exhausted', updated_at = ? WHERE id = ?",
                (datetime.now().isoformat(), key["id"])
            )
            alerts.append(f"🚨 *{key['key_name']}* 已耗尽！请立即补货")

        elif usage_pct >= 80:
            alerts.append(
                f"⚠️ *{key['key_name']}* 已用 {usage_pct:.0f}%，"
                f"剩余 {remaining} {key['quota_type']}"
            )

    conn.commit()
    conn.close()

    if alerts:
        message = "📊 *Key 额度预警*\n\n" + "\n".join(alerts)
        send_telegram(message)

    print(f"[{datetime.now()}] Health check done, {len(alerts)} alerts")


def sync_usage_from_newapi():
    """从 new-api 同步各渠道的使用量"""
    channels = get_channels_from_newapi()
    if not channels:
        return

    conn = sqlite3.connect(DB_PATH)

    for ch in channels:
        channel_id = ch.get("id")
        used_quota = ch.get("used_quota", 0)

        conn.execute(
            "UPDATE key_inventory SET used_quota = ?, updated_at = ? WHERE newapi_channel_id = ?",
            (used_quota, datetime.now().isoformat(), channel_id)
        )

    conn.commit()
    conn.close()
    print(f"[{datetime.now()}] Synced usage from {len(channels)} channels")


def daily_report():
    """每日成本报告"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    keys = conn.execute("SELECT * FROM key_inventory").fetchall()

    active_count = sum(1 for k in keys if k["status"] == "active")
    exhausted_count = sum(1 for k in keys if k["status"] == "exhausted")
    total_cost = sum(k["purchase_price_cny"] for k in keys if k["status"] in ("active", "exhausted"))

    active_keys_info = []
    for k in keys:
        if k["status"] == "active":
            remaining = k["total_quota"] - k["used_quota"]
            pct = k["used_quota"] / k["total_quota"] * 100 if k["total_quota"] > 0 else 0
            active_keys_info.append(f"  • {k['key_name']}: {pct:.0f}% used, {remaining} left")

    message = (
        f"📊 *每日 Key 库存报告*\n"
        f"日期: {date.today()}\n\n"
        f"活跃 Key: {active_count}\n"
        f"已耗尽: {exhausted_count}\n"
        f"本月采购成本: ¥{total_cost:.1f}\n\n"
        f"*活跃 Key 详情:*\n" + "\n".join(active_keys_info)
    )

    send_telegram(message)
    conn.close()


def add_key(key_name: str, provider: str, model: str, price_cny: float,
            total_quota: int, quota_type: str = "calls",
            source: str = "", channel_id: int = None, notes: str = ""):
    """添加新 Key 到库存"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO key_inventory
        (key_name, provider, model, purchase_price_cny, purchase_date,
         total_quota, quota_type, source, newapi_channel_id, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (key_name, provider, model, price_cny, date.today().isoformat(),
          total_quota, quota_type, source, channel_id, notes))
    conn.commit()
    conn.close()
    print(f"Added key: {key_name}")


def list_keys():
    """列出所有 Key"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    keys = conn.execute("SELECT * FROM key_inventory ORDER BY status, provider").fetchall()
    conn.close()

    print(f"\n{'='*70}")
    print(f"{'Name':<20} {'Provider':<10} {'Status':<10} {'Used':<15} {'Cost':<10} {'Source':<15}")
    print(f"{'='*70}")
    for k in keys:
        used_str = f"{k['used_quota']}/{k['total_quota']}"
        print(f"{k['key_name']:<20} {k['provider']:<10} {k['status']:<10} {used_str:<15} ¥{k['purchase_price_cny']:<9} {k['source'] or '':<15}")
    print()


if __name__ == "__main__":
    init_db()
    print(f"Key Manager started. Check interval: {CHECK_INTERVAL}s")
    print(f"Database: {DB_PATH}")

    # 启动时立即执行一次
    sync_usage_from_newapi()
    check_key_health()

    # 定时任务
    schedule.every(CHECK_INTERVAL).seconds.do(sync_usage_from_newapi)
    schedule.every(CHECK_INTERVAL).seconds.do(check_key_health)
    schedule.every().day.at("09:00").do(daily_report)

    while True:
        schedule.run_pending()
        time.sleep(60)
