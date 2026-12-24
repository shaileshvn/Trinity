"""Workflow engine — DAG-based multi-agent pipelines."""

from trinity.workflow.builder import WorkflowBuilder
from trinity.workflow.engine import WorkflowEngine
from trinity.workflow.graph import WorkflowGraph
from trinity.workflow.loader import load_workflow
from trinity.workflow.types import (
    WorkflowEdge,
    WorkflowNode,
    WorkflowResult,
    WorkflowStepResult,
)

__all__ = [
    "WorkflowBuilder",
    "WorkflowEdge",
    "WorkflowEngine",
    "WorkflowGraph",
    "WorkflowNode",
    "WorkflowResult",
    "WorkflowStepResult",
    "load_workflow",
]
