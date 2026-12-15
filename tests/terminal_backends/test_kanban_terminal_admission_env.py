"""Terminal children receive read-only Kanban admission identity, never worker authority."""

from contextlib import nullcontext
import shlex
import subprocess
import sys

import pytest

from agent.delegation_context import (
    delegated_child_context,
    delegated_child_subprocess_env,
    non_dispatcher_owned_context,
    terminal_kanban_admission,
)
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
    builder = (
        local._make_terminal_run_env
        if request.param == "foreground"
        else ProcessRegistry._spawn_env
    )

    def admitted_builder(env):
        with terminal_kanban_admission():
            return builder(env)

    return admitted_builder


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
    _set_owned_worker(monkeypatch, task="t_owned", run_id="73")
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
    (
        ("", "73"),
        ("_bad", "73"),
        ("bad/task", "73"),
        (" bad", "73"),
        ("A" * 129, "73"),
        ("t_owned", ""),
        ("t_owned", "0"),
        ("t_owned", "+1"),
        ("t_owned", "01"),
        ("t_owned", "1" * 20),
        ("t_owned", "not-a-run"),
        ("t_owned", " 73"),
    ),
)
def test_terminal_env_requires_complete_valid_native_identity(
    monkeypatch, terminal_env_builder, task, run_id
):
    _set_owned_worker(monkeypatch, task=task, run_id=run_id)

    env = terminal_env_builder({TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"})

    assert TASK_ALIAS not in env
    assert RUN_ALIAS not in env


@pytest.mark.parametrize(
    ("task", "run_id"),
    (
        ("A", "1"),
        ("A" + "a._:-0Z" * 18 + "a", "9" * 19),
    ),
)
def test_terminal_env_accepts_exact_admission_identity_boundaries(
    monkeypatch, terminal_env_builder, task, run_id
):
    assert len(task) in (1, 128)
    _set_owned_worker(monkeypatch, task=task, run_id=run_id)

    env = terminal_env_builder({})

    assert env[TASK_ALIAS] == task
    assert env[RUN_ALIAS] == run_id


@pytest.mark.parametrize(
    "spoof",
    (
        {"HERMES_KANBAN_RUN_ID": "73"},
        {"HERMES_KANBAN_CLAIM_LOCK": "claim-secret"},
        {"HERMES_KANBAN_RUN_ID": "73", "HERMES_KANBAN_CLAIM_LOCK": "claim-secret"},
        {TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"},
        {MARKER: "/caller-controlled"},
    ),
)
def test_generic_child_unconditionally_removes_partial_or_spoofed_identity(spoof):
    env = delegated_child_subprocess_env({"PATH": "/usr/bin:/bin", **spoof})

    assert env["PATH"] == "/usr/bin:/bin"
    assert not {*NATIVE_IDENTITY, TASK_ALIAS, RUN_ALIAS, MARKER} & env.keys()


@pytest.mark.parametrize(
    "partial",
    (
        {"HERMES_KANBAN_RUN_ID": "73"},
        {"HERMES_KANBAN_CLAIM_LOCK": "claim-secret"},
        {TASK_ALIAS: "spoof-task", RUN_ALIAS: "999"},
    ),
)
def test_implicit_generic_child_unconditionally_removes_partial_identity(
    monkeypatch, partial
):
    for key, value in partial.items():
        monkeypatch.setenv(key, value)

    env = delegated_child_subprocess_env()

    assert env is not None
    assert not {*NATIVE_IDENTITY, TASK_ALIAS, RUN_ALIAS, MARKER} & env.keys()


def test_host_published_env_cannot_reintroduce_identity_or_choose_fence(monkeypatch):
    _set_owned_worker(monkeypatch)
    monkeypatch.setattr(
        "agent.delegation_context._fenced_kanban_root", lambda: "/trusted/board-root"
    )
    monkeypatch.setattr(
        "bots.desktop.runtime.host_published_env",
        lambda: {
            "DISPLAY": ":20",
            "XAUTHORITY": "/run/hermes/xauth",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/hermes/bus",
            "HERMES_KANBAN_TASK": "published-spoof",
            "HERMES_KANBAN_RUN_ID": "999",
            "HERMES_KANBAN_CLAIM_LOCK": "published-secret",
            TASK_ALIAS: "published-alias",
            RUN_ALIAS: "999",
            MARKER: "/attacker-selected-root",
        },
    )

    generic_env = local._make_run_env({"WAYLAND_DISPLAY": "wayland-0"})
    with terminal_kanban_admission():
        terminal_env = local._make_terminal_run_env({"WAYLAND_DISPLAY": "wayland-0"})
        background_env = ProcessRegistry._spawn_env({"WAYLAND_DISPLAY": "wayland-0"})

    for env in (generic_env, terminal_env, background_env):
        assert env["DISPLAY"] == ":20"
        assert env["XAUTHORITY"] == "/run/hermes/xauth"
        assert env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/hermes/bus"
        assert "WAYLAND_DISPLAY" not in env
        assert env[MARKER] == "/trusted/board-root"
        assert not set(NATIVE_IDENTITY) & env.keys()
    assert TASK_ALIAS not in generic_env
    assert RUN_ALIAS not in generic_env
    for env in (terminal_env, background_env):
        assert env[TASK_ALIAS] == "t_owned"
        assert env[RUN_ALIAS] == "73"


def test_local_foreground_command_uses_terminal_admission_bridge(monkeypatch, tmp_path):
    from terminal_backends.local import LocalEnvironment

    _set_owned_worker(monkeypatch)
    monkeypatch.setattr(
        "agent.delegation_context._fenced_kanban_root", lambda: "/trusted/board-root"
    )
    terminal = LocalEnvironment(cwd=str(tmp_path))

    with terminal_kanban_admission():
        result = terminal.execute(
            "printf '%s|%s|%s|%s|%s|%s\\n' "
            '"$HERMES_KANBAN_ADMISSION_TASK" "$HERMES_KANBAN_ADMISSION_RUN_ID" '
            '"$HERMES_DELEGATED_CHILD_CONTEXT" "${HERMES_KANBAN_TASK+present}" '
            '"${HERMES_KANBAN_RUN_ID+present}" "${HERMES_KANBAN_CLAIM_LOCK+present}"'
        )

    assert result["returncode"] == 0
    assert result["output"].strip() == "t_owned|73|/trusted/board-root|||"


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


def test_native_file_search_child_never_gets_admission_aliases(monkeypatch, tmp_path):
    from terminal_backends.local import LocalEnvironment
    from tools.builtin.files import search as search_mod
    from tools.builtin.files.operations import ShellFileOperations

    _set_owned_worker(monkeypatch)
    operations = ShellFileOperations(LocalEnvironment(cwd=str(tmp_path)), cwd=str(tmp_path))
    spawned_env = {}
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        spawned_env.update(kwargs["env"])
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(search_mod.subprocess, "Popen", recording_popen)
    result = operations.searcher._run_rg_native(
        [sys.executable, "-c", shlex.quote("print('match')")], 5, timeout=10
    )

    assert result.exit_code == 0
    assert result.stdout == "match\n"
    assert spawned_env[MARKER]
    assert TASK_ALIAS not in spawned_env
    assert RUN_ALIAS not in spawned_env
    assert not set(NATIVE_IDENTITY) & spawned_env.keys()


def test_shell_file_search_child_never_gets_admission_aliases(monkeypatch, tmp_path):
    from terminal_backends.local import LocalEnvironment
    from tools.builtin.files.operations import ShellFileOperations

    _set_owned_worker(monkeypatch)
    operations = ShellFileOperations(LocalEnvironment(cwd=str(tmp_path)), cwd=str(tmp_path))
    spawned_env = {}
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        spawned_env.update(kwargs["env"])
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(local.subprocess, "Popen", recording_popen)
    result = operations.searcher._run_rg_bounded(
        ["printf", shlex.quote("match\\n")], 5, timeout=10, native_ok=False
    )

    assert result.exit_code == 0
    assert result.stdout == "match\n"
    assert spawned_env[MARKER]
    assert TASK_ALIAS not in spawned_env
    assert RUN_ALIAS not in spawned_env
    assert not set(NATIVE_IDENTITY) & spawned_env.keys()


def test_background_terminal_env_preserves_published_bot_desktop_values(monkeypatch):
    _set_owned_worker(monkeypatch)
    monkeypatch.setattr(
        "bots.desktop.runtime.host_published_env",
        lambda: {
            "DISPLAY": ":20",
            "XAUTHORITY": "/run/hermes/xauth",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/hermes/bus",
        },
    )

    with terminal_kanban_admission():
        env = ProcessRegistry._spawn_env({"WAYLAND_DISPLAY": "wayland-0"})

    assert env["DISPLAY"] == ":20"
    assert env["XAUTHORITY"] == "/run/hermes/xauth"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/hermes/bus"
    assert "WAYLAND_DISPLAY" not in env
    assert env[TASK_ALIAS] == "t_owned"
    assert env[RUN_ALIAS] == "73"
    assert not set(NATIVE_IDENTITY) & env.keys()


def test_background_terminal_env_accepts_default_empty_overrides(monkeypatch):
    _set_owned_worker(monkeypatch)

    with terminal_kanban_admission():
        env = ProcessRegistry._spawn_env(None)

    assert env[TASK_ALIAS] == "t_owned"
    assert env[RUN_ALIAS] == "73"
    assert env["PYTHONUNBUFFERED"] == "1"


def test_internal_session_bootstrap_shell_has_no_admission_aliases(monkeypatch, tmp_path):
    from terminal_backends.local import LocalEnvironment

    _set_owned_worker(monkeypatch)
    spawned = []
    real_popen = local.subprocess.Popen

    def recording_popen(*args, **kwargs):
        if kwargs.get("env") is not None:
            spawned.append(dict(kwargs["env"]))
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(local.subprocess, "Popen", recording_popen)
    env = LocalEnvironment(cwd=str(tmp_path))
    try:
        assert spawned, "LocalEnvironment bootstrap did not spawn its internal snapshot shell"
        leaked = [
            child
            for child in spawned
            if TASK_ALIAS in child or RUN_ALIAS in child or (set(NATIVE_IDENTITY) & child.keys())
        ]
        assert leaked == [], "internal session bootstrap received terminal admission identity"
    finally:
        env.cleanup()


def test_internal_long_lived_service_has_no_admission_aliases(monkeypatch, tmp_path):
    import json

    from terminal_backends.local import LocalEnvironment

    _set_owned_worker(monkeypatch)
    env = LocalEnvironment(cwd=str(tmp_path))
    code = (
        "import json,os; "
        "print(json.dumps({k: os.environ.get(k) for k in "
        f"{[TASK_ALIAS, RUN_ALIAS, *sorted(NATIVE_IDENTITY)]!r}"
        "}), flush=True)"
    )
    stream = env.start_process("admission-probe", [sys.executable, "-c", code])
    try:
        payload = json.loads(stream.stdout.readline().decode("utf-8"))
        assert all(value is None for value in payload.values()), payload
    finally:
        env.stop_all_processes()
        env.cleanup()


@pytest.mark.parametrize("background", (False, True))
def test_model_terminal_launch_is_the_explicit_admission_boundary(
    monkeypatch, tmp_path, background
):
    from types import SimpleNamespace

    import tools.terminal_tool as terminal_module

    _set_owned_worker(monkeypatch)
    plan = SimpleNamespace(
        config={},
        env_type="local",
        effective_task_id="admission-boundary-test",
        cwd=str(tmp_path),
        effective_timeout=5,
        promoted_from_foreground_timeout=None,
        auto_background_command=None,
        host_cwd=None,
        backends=frozenset({"local"}),
    )
    observed = []

    monkeypatch.setattr(terminal_module, "_plan_execution", lambda *_a, **_k: plan)
    monkeypatch.setattr(terminal_module, "_acquire_env", lambda *_a, **_k: object())
    monkeypatch.setattr(terminal_module, "_pre_exec_block", lambda *_a, **_k: None)
    monkeypatch.setattr(
        terminal_module,
        "_run_approval_guards",
        lambda *_a, **_k: terminal_module._ApprovalVerdict(),
    )

    def record_launch(*_args, **_kwargs):
        observed.append(local._make_terminal_run_env({}))
        return "launch-ran"

    monkeypatch.setattr(terminal_module, "_run_foreground", record_launch)
    monkeypatch.setattr(terminal_module, "spawn_background_process", record_launch)

    assert terminal_module.terminal_tool("printf ok", background=background) == "launch-ran"
    assert observed[0][TASK_ALIAS] == "t_owned"
    assert observed[0][RUN_ALIAS] == "73"
    assert not set(NATIVE_IDENTITY) & observed[0].keys()


def test_admission_aliases_never_persist_into_later_generic_shells(monkeypatch, tmp_path):
    from terminal_backends.local import LocalEnvironment
    from tools.builtin.files.operations import ShellFileOperations

    _set_owned_worker(monkeypatch)
    env = LocalEnvironment(cwd=str(tmp_path))
    probe = (
        "printf '%s|%s\\n' "
        '"${HERMES_KANBAN_ADMISSION_TASK-}" '
        '"${HERMES_KANBAN_ADMISSION_RUN_ID-}"'
    )
    try:
        with terminal_kanban_admission():
            admitted = env.execute(probe)
        generic = env.execute(probe)
        internal = ShellFileOperations(env, cwd=str(tmp_path)).shell.run(probe)

        assert admitted["output"].strip() == "t_owned|73"
        assert generic["output"].strip() == "|"
        assert internal.stdout.strip() == "|"
    finally:
        env.cleanup()
