"""transforms imports BOTH a sibling module (features) AND a subpackage chain
(utils.setup -> utils.config). All resolve from the inlined tree at runtime."""
from mypkg.features import add_velocity        # sibling module
from mypkg.utils.setup import make_scaler       # subpackage -> transitive import


def normalize(rows: list[dict]) -> list[dict]:
    scale = make_scaler()                        # runs utils.setup, which ran utils.config
    out = []
    for r in rows:
        r = dict(r)
        r["amount"] = scale(r["amount"])
        out.append(r)
    return add_velocity(out)
