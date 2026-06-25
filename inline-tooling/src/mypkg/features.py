"""Another module in the package, imported by transforms.py."""


def add_velocity(rows: list[dict]) -> list[dict]:
    seen: dict = {}
    for r in rows:
        k = r.get("account", "?")
        seen[k] = seen.get(k, 0) + 1
        r["velocity"] = seen[k]
    return rows
