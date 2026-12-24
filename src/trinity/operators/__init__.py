"""Operators — persistent, scheduled autonomous agents."""

from trinity.operators.loader import load_operator
from trinity.operators.manager import OperatorManager
from trinity.operators.types import OperatorManifest

__all__ = ["OperatorManifest", "OperatorManager", "load_operator"]
