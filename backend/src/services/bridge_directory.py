"""绕行桥与巡检时段为基础台账，通过迁移后的演示装载维护，接口只读。"""
from src.database import pool
from src.models import bridges


def list_bridges(limit, offset):
    with pool.connection() as conn:
        return bridges.list_bridges(conn, limit, offset)


def list_slots(bridge_id, limit, offset):
    with pool.connection() as conn:
        return bridges.list_slots(conn, bridge_id, limit, offset)
