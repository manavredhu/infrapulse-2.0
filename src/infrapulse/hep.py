"""Optional HEP numeric integrity adapter, not a cloud scenario or fake ground truth."""

from pathlib import Path

import numpy as np

from .data import sha, write_json
from .quality import QualityError


def inspect_root(path: Path, tree: str, branch: str, out: Path):
    import uproot

    with uproot.open(path) as file:
        obj = file[tree]
        if obj.num_entries > 500_000:
            raise ValueError("ROOT branch exceeds bounded row count")
        values = obj[branch].array(library="np")
    a = np.asarray(values)
    if a.ndim != 1 or a.dtype.kind not in "iuf":
        raise ValueError("Expected one flat real-valued numeric branch")
    count = int(np.isfinite(a).sum())
    blocked = [] if len(a) > 0 and count == len(a) else ["empty_or_nonfinite"]
    report = {
        "source_kind": "hep_numeric_integrity_only",
        "tree": tree,
        "branch": branch,
        "input_sha256": sha(path),
        "rows": len(a),
        "finite": count,
        "nonfinite": len(a) - count,
        "status": "BLOCKED" if blocked else "PASS",
        "blocking": blocked,
        "note": "Same strict finite/nonempty integrity criterion as telemetry; no service labels or imposed nonnegative units, and no cloud benchmark.",
    }
    write_json(out, report)
    if blocked:
        raise QualityError(report)
    return report
