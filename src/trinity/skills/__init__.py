"""Skill system — reusable multi-tool compositions."""

from trinity.skills.dependency import (
    DependencyCycleError,
    DepthExceededError,
    build_dependency_graph,
    compute_capability_union,
    validate_dependencies,
)
from trinity.skills.executor import SkillExecutor, SkillResult
from trinity.skills.importer import ImportResult, SkillImporter
from trinity.skills.loader import (
    discover_skills,
    load_skill,
    load_skill_directory,
    load_skill_markdown,
)
from trinity.skills.manager import SkillManager
from trinity.skills.parser import SkillParseError, SkillParser
from trinity.skills.tool_adapter import SkillTool
from trinity.skills.tool_translator import TOOL_TRANSLATION, ToolTranslator
from trinity.skills.types import SkillManifest, SkillStep

__all__ = [
    "DependencyCycleError",
    "DepthExceededError",
    "ImportResult",
    "SkillExecutor",
    "SkillImporter",
    "SkillManager",
    "SkillManifest",
    "SkillParseError",
    "SkillParser",
    "SkillResult",
    "SkillStep",
    "SkillTool",
    "TOOL_TRANSLATION",
    "ToolTranslator",
    "build_dependency_graph",
    "compute_capability_union",
    "discover_skills",
    "load_skill",
    "load_skill_directory",
    "load_skill_markdown",
    "validate_dependencies",
]
