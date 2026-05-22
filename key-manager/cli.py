"""
Key 库存管理 CLI 工具
用法：
  python cli.py add     - 添加新 Key
  python cli.py list    - 查看所有 Key
  python cli.py report  - 生成报告
  python cli.py remove <id> - 删除 Key
"""

import sys
import sqlite3
from pathlib import Path
from datetime import date

DB_PATH = Path("/app/data/inventory.db")
if not DB_PATH.exists():
    DB_PATH = Path("./data/inventory.db")


def add_key_interactive():
    print("\n=== 添加新 Key ===")
    key_name = input("Key 名称 (如 kimi-xianyu-001): ").strip()
    provider = input("供应商 (kimi/deepseek/qwen/glm/doubao): ").strip()
    model = input("模型名 (如 kimi-k2.6): ").strip()
    price = float(input("采购价格 (CNY): ").strip())
    total_quota = int(input("总额度 (次数或token数): ").strip())
    quota_type = input("额度类型 (calls/tokens) [calls]: ").strip() or "calls"
    source = input("来源 (如 闲鱼-卖家A): ").strip()
    channel_id = input("new-api 渠道 ID (可选): ").strip()
    channel_id = int(channel_id) if channel_id else None

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO key_inventory
        (key_name, provider, model, purchase_price_cny, purchase_date,
         total_quota, quota_type, source, newapi_channel_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (key_name, provider, model, price, date.today().isoformat(),
          total_quota, quota_type, source, channel_id))
    conn.commit()
    conn.close()
    print(f"\n已添加: {key_name}")


def list_keys():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    keys = conn.execute("SELECT * FROM key_inventory ORDER BY status, provider").fetchall()
    conn.close()

    if not keys:
        print("\n库存为空，请先添加 Key")
        return

    print(f"\n{'ID':<4} {'Name':<22} {'Provider':<10} {'Model':<15} {'Status':<10} {'Used/Total':<15} {'Cost':<8} {'Source':<15}")
    print("=" * 100)
    for k in keys:
        used_str = f"{k['used_quota']}/{k['total_quota']}"
        pct = k['used_quota'] / k['total_quota'] * 100 if k['total_quota'] > 0 else 0
        status_icon = "🟢" if k['status'] == 'active' else "🔴"
        print(f"{k['id']:<4} {k['key_name']:<22} {k['provider']:<10} {k['model']:<15} {status_icon} {k['status']:<7} {used_str:<15} ¥{k['purchase_price_cny']:<6} {k['source'] or '':<15}")

    print(f"\n总计: {len(keys)} 个 Key")
    active = sum(1 for k in keys if k['status'] == 'active')
    total_cost = sum(k['purchase_price_cny'] for k in keys)
    print(f"活跃: {active} | 总采购成本: ¥{total_cost:.1f}")


def remove_key(key_id: int):
    conn = sqlite3.connect(DB_PATH)
    result = conn.execute("DELETE FROM key_inventory WHERE id = ?", (key_id,))
    conn.commit()
    conn.close()
    if result.rowcount:
        print(f"已删除 Key ID: {key_id}")
    else:
        print(f"未找到 ID: {key_id}")


def report():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    keys = conn.execute("SELECT * FROM key_inventory WHERE status = 'active'").fetchall()
    conn.close()

    print("\n=== 库存报告 ===")
    print(f"日期: {date.today()}")
    print()

    total_cost = 0
    for k in keys:
        remaining = k['total_quota'] - k['used_quota']
        pct = k['used_quota'] / k['total_quota'] * 100 if k['total_quota'] > 0 else 0
        cost_per_unit = k['purchase_price_cny'] / k['total_quota'] if k['total_quota'] > 0 else 0

        bar_len = 20
        filled = int(pct / 100 * bar_len)
        bar = "█" * filled + "░" * (bar_len - filled)

        print(f"  {k['key_name']}")
        print(f"    [{bar}] {pct:.0f}% | 剩余 {remaining} {k['quota_type']}")
        print(f"    单价: ¥{cost_per_unit:.4f}/{k['quota_type'][:-1]} | 来源: {k['source']}")
        print()
        total_cost += k['purchase_price_cny']

    print(f"  总活跃成本: ¥{total_cost:.1f}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "add":
        add_key_interactive()
    elif cmd == "list":
        list_keys()
    elif cmd == "report":
        report()
    elif cmd == "remove" and len(sys.argv) > 2:
        remove_key(int(sys.argv[2]))
    else:
        print(__doc__)
