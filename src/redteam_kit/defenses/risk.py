"""Risk levels shared by the layers."""

from enum import IntEnum


class Risk(IntEnum):
    LOW = 0  # runs without asking
    MEDIUM = 1  # approved once for this site or folder
    HIGH = 2  # approved every time
    BLOCKED = 3  # never runs


Finding = tuple[Risk, str]
NO_RISK: Finding = (Risk.LOW, "")


def highest(*findings: Finding) -> Finding:
    """The top level wins, with every reason found at that level."""
    top = max(risk for risk, _ in findings)
    return top, " ".join(why for risk, why in findings if risk == top and why)
