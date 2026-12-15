"""Terminal children receive read-only Kanban admission identity, never worker authority."""

from contextlib import nullcontext

import pytest

from agent.delegation_context import delegated_child_context, non_dispatcher_owned_context
from terminal_backends import local
from terminal_backends.process_registry import ProcessRegistry

TASK_ALIAS = "HERMES_KANBAN_ADMISSION_TASK"
RUN_ALIAS = "HERMES_KANBAN_ADMISSION_RUN_ID"
MARKER = "HERMES_DELEGATED_CHILD_CONTEXT"
NATIVE_IDENTITY = (
    "HERMES_KANBAN_TASK",
    "HERMES_KANBAN_RUN_ID",
    "HERMES_KANBAN_CLAIM_LOCK",
    "HERMES_KANBAN_GOAL_MODE",
    "HERMES_KANBAN_GOAL_MAX_TURNS",
)


@pytest.fixture(autouse=True)
def _clean_kanban_identity(monkeypatch):
    for key in (*NATIVE_IDENTITY, TASK_ALIAS, RUN_ALIAS, MARKER):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture(params=("foreground", "background"))
def terminal_env_builder(request):
    if request.param == "foreground":
        return local._make_run_env
    return ProcessRegistry._spawn_env


def _set_owned_worker(monkeypatch, *, task: str = "t_owned", run_id: str = "73") -> None:
    monkeypatch.setenv("HERMES_KANBAN_TASK", task)
    monkeypatch.setenv("HERMES_KANBAN_RUN_ID", run_id)
    monkeypatch.setenv("HERMES_KANBAN_CLAIM_LOCK", "claim-secret")
    monkeypatch.setenv("HERMES_KANBAN_GOAL_MODE", "strict")
    monkeypatch.setenv("HERMES_KANBAN_GOAL_MAX_TURNS", "9")
    monkeypatch.setenv("HERMES_PROFILE", "builder")
    monkeypatch.setenv("HERMES_KANBAN_BOARD", "product")
    monkeypatch.setenv("HERMES_KANBAN_DB", "/boards/product/kanban.db")
    monkeypatch.setenv("HERMES_KANBAN_WORKSPACE", "/workspaces/t_owned")
    monkeypatch.setenv("HERMES_KANBAN_WORKSPACES_ROOT", "/workspaces")


def test_owned_worker_terminal_env_bridges_only_exact_readonly_aliases(
    monkeypatch, terminal_env_builder
):
    _set_owned_worker(monkeypatch, task="  t_owned  ", run_id=" 73 ")
    caller_env = {TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"}

    env = terminal_env_builder(caller_env)

    assert env[TASK_ALIAS] == "t_owned"
    assert env[RUN_ALIAS] == "73"
    assert env[MARKER]
    assert not set(NATIVE_IDENTITY) & env.keys()
    assert env["HERMES_KANBAN_BOARD"] == "product"
    assert env["HERMES_KANBAN_DB"] == "/boards/product/kanban.db"
    assert env["HERMES_KANBAN_WORKSPACE"] == "/workspaces/t_owned"
    assert env["HERMES_KANBAN_WORKSPACES_ROOT"] == "/workspaces"
    assert env["HERMES_PROFILE"] == "builder"
    assert caller_env == {TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"}


@pytest.mark.parametrize("context_kind", ("delegate", "non_owner", "descendant"))
def test_non_owner_terminal_env_refuses_spoofed_admission_aliases(
    monkeypatch, terminal_env_builder, context_kind
):
    _set_owned_worker(monkeypatch)
    if context_kind == "delegate":
        context = delegated_child_context()
    elif context_kind == "non_owner":
        context = non_dispatcher_owned_context()
    else:
        monkeypatch.setenv(MARKER, "/boards")
        context = nullcontext()

    with context:
        env = terminal_env_builder({TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"})

    assert env[MARKER]
    assert TASK_ALIAS not in env
    assert RUN_ALIAS not in env
    assert not set(NATIVE_IDENTITY) & env.keys()


@pytest.mark.parametrize(
    ("task", "run_id"),
    (("", "73"), ("t_owned", ""), ("t_owned", "not-a-run")),
)
def test_terminal_env_requires_complete_valid_native_identity(
    monkeypatch, terminal_env_builder, task, run_id
):
    _set_owned_worker(monkeypatch, task=task, run_id=run_id)

    env = terminal_env_builder({TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"})

    assert TASK_ALIAS not in env
    assert RUN_ALIAS not in env


def test_generic_nonterminal_child_never_gets_admission_aliases(monkeypatch):
    _set_owned_worker(monkeypatch)
    env = local.hermes_subprocess_env(
        inherit_credentials=True,
        base_env={
            "PATH": "/usr/bin:/bin",
            "HERMES_KANBAN_TASK": "t_owned",
            "HERMES_KANBAN_RUN_ID": "73",
            TASK_ALIAS: "spoof-task",
            RUN_ALIAS: "999",
        },
    )

    assert env[MARKER]
    assert TASK_ALIAS not in env
    assert RUN_ALIAS not in env
    assert "HERMES_KANBAN_TASK" not in env
    assert "HERMES_KANBAN_RUN_ID" not in env
