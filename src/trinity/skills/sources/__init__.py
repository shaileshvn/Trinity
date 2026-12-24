"""Skill source resolvers — Hermes, OpenClaw, generic GitHub."""

from trinity.skills.sources.base import ResolvedSkill, SourceResolver
from trinity.skills.sources.github import GitHubResolver
from trinity.skills.sources.hermes import HERMES_REPO_URL, HermesResolver
from trinity.skills.sources.openclaw import OPENCLAW_REPO_URL, OpenClawResolver

__all__ = [
    "GitHubResolver",
    "HERMES_REPO_URL",
    "HermesResolver",
    "OPENCLAW_REPO_URL",
    "OpenClawResolver",
    "ResolvedSkill",
    "SourceResolver",
]
