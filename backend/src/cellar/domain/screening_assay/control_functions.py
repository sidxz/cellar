"""Control functions in a per-well formula: ``neg_mean([Tm])`` is the mean Tm of the plate's
negative-control wells. Pure: finds the calls and rewrites each to a bracketed name the
formula evaluator binds like any readout."""

from __future__ import annotations

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cellar.domain.shared.enums import WellType

CONTROL_FUNCTIONS: tuple[str, ...] = (
    "neg_mean",
    "pos_mean",
    "ref_mean",
    "blank_mean",
    "neg_sd",
    "pos_sd",
)
_ROLES = {
    "neg": WellType.NEGATIVE_CONTROL,
    "pos": WellType.POSITIVE_CONTROL,
    "ref": WellType.REFERENCE,
    "blank": WellType.BLANK,
}
_CALL_RE = re.compile(r"\b(neg|pos|ref|blank)_(mean|sd)\(\s*\[([^\[\]]+)\]\s*\)")


@dataclass(frozen=True)
class ControlRef:
    """One control function call: the function and the readout it averages."""

    function: str
    readout: str

    @property
    def role(self) -> WellType:
        return _ROLES[self.function.split("_")[0]]

    @property
    def stat(self) -> Literal["mean", "sd"]:
        return "sd" if self.function.endswith("_sd") else "mean"

    @property
    def key(self) -> str:
        """The bracketed name the call becomes: ``neg_mean(Tm)``."""
        return f"{self.function}({self.readout})"


def control_refs(formula: str) -> list[ControlRef]:
    """The control function calls in ``formula``, each once, in order of appearance."""
    refs = [ControlRef(f"{m[1]}_{m[2]}", m[3].strip()) for m in _CALL_RE.finditer(formula)]
    return list(dict.fromkeys(refs))


def bind_control_refs(formula: str) -> str:
    """Each call becomes ``[<key>]``, a name the evaluator binds to the plate's number."""
    return _CALL_RE.sub(lambda m: f"[{m[1]}_{m[2]}({m[3].strip()})]", formula)


def control_value(values: Sequence[float], stat: str) -> float | None:
    """The mean (one value or more) or sample SD (two or more); None when too few."""
    if stat == "sd":
        return statistics.stdev(values) if len(values) >= 2 else None
    return statistics.fmean(values) if values else None
