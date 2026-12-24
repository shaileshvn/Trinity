"""External-framework subprocess backends (Hermes Agent, OpenClaw)."""

from trinity.evals.backends.external.hermes_agent import HermesBackend
from trinity.evals.backends.external.openclaw import OpenClawBackend

__all__ = ["HermesBackend", "OpenClawBackend"]
