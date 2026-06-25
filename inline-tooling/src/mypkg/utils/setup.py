"""Imported by transforms; itself imports utils.config (transitive)."""
from mypkg.utils.config import get_config


def make_scaler():
    div = get_config()["amount_divisor"]
    return lambda x: float(x) / div
