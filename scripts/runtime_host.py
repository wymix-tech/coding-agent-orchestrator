"""Best-effort host observations with start-time Work binding, never execution proof."""
from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

from scripts.cao_tool_policy import _collect_values_for_keys, _event_key, SHELL_TOOLS, tool_is_mutating
from scripts.runtime_store import event_key, observation, read_record, safe_path, settings


def call_key(raw: dict, host: str, session: str) -> str | None:
    call = _event_key(raw, "tool_call_id", "toolCallId", "tool_use_id", "call_id")
    return "call-" + event_key(host, session, call) if call and session else None


def binding(repo: Path, raw: dict, host: str, session: str) -> dict | None:
    key = call_key(raw, host, session)
    if not key:
        return None
    return (read_record(safe_path(repo, '_unassigned', 'bindings', key + '.json'))
            or read_record(safe_path(repo, "_unassigned", "observations", key + ".json")))


def _put(repo: Path, wid: str, identity: str, record: dict) -> None:
    path = safe_path(repo, wid, "observations", identity + ".json")
    previous = read_record(path)
    occurred = previous.get("occurred_at") if previous else time.time()
    observation(repo, wid, identity, {**record, "occurred_at": occurred,
                                    "recorded_at": occurred, "idempotency_key": identity})


def _meaningful(raw: dict, repo=None) -> bool:
    tool = _event_key(raw, "tool_name", "toolName", "toolname", "tool", "name").lower()
    commands = _collect_values_for_keys(raw, {"command", "cmd"})
    if not commands and tool in SHELL_TOOLS:
        payload = raw.get("input") or raw.get("tool_input") or raw.get("arguments") or raw.get("params")
        if isinstance(payload, str):
            commands = [payload]
    if commands:
        try:
            # Control commands create their own lifecycle/run records. No recursion.
            from scripts.cao_tool_policy import control_shell_segments, tool_cwd
            if all(control_shell_segments(command, tool_cwd(raw, repo)) for command in commands):
                return False
        except ValueError:
            pass
        if any(re.search(r"\b(test|pytest|unittest|build|verify|mvn|gradle|openspec|specify|bmad)\b", c) for c in commands):
            return True
    # Unknown plugin tools may launch work; their name/action is no read-only proof.
    return tool_is_mutating(raw) or tool not in {'bash', 'shell', 'exec_command', 'read', 'ls', 'grep', 'find', 'search_code', 'contact_supervisor', 'ask_user_question', 'askuserquestion', 'request_user_input'}


def _effect_details(repo, raw):
    from scripts.cao_tool_policy import tool_effect
    from scripts.path_guard import repo_file
    analysis = tool_effect(raw, repo)
    tool = _event_key(raw, 'tool_name', 'toolName', 'toolname', 'tool', 'name').lower()
    if tool in {'subagent', 'agent', 'task', 'spawn_agent', 'parallel', 'dispatch_agent'}:
        # A task description or absent child extension is not a read-only fact.
        analysis = {**analysis, 'effect': 'unknown', 'targets': []}
    targets, omitted = [], 0
    truncated = False
    for value in analysis['targets'] if analysis['effect'] != 'read' else []:
        try:
            name = repo_file(repo, value).relative_to(repo.resolve()).as_posix()
        except (ValueError, OSError):
            omitted += 1
            continue
        if name in targets:
            continue
        if len(targets) >= 20 or len(name.encode('utf-8')) > 256:
            omitted += 1
            truncated = True
        else:
            targets.append(name)
    # Keep external identities opaque, with component boundaries for ancestor overlap.
    # Resolve aliases before hashing; no external filename enters runtime records.
    import hashlib
    external = []
    unknown = analysis['effect'] == 'unknown' or bool(analysis['diagnostics']) or truncated
    for value in analysis['targets'] if analysis['effect'] != 'read' else []:
        try:
            path = Path(value).resolve()
            if not path.is_relative_to(repo.resolve()):
                identity = '/'.join(hashlib.sha256(part.encode()).hexdigest() for part in path.parts)
                if identity not in external:
                    external.append(identity)
        except (ValueError, OSError, RuntimeError):
            unknown = True
    # Bounds must degrade to unknown rather than silently losing scope.
    if len(external) > 20 or any(len(value) > 8192 for value in external):
        unknown = True
        external = [value for value in external[:20] if len(value) <= 8192]
    scope = {'repository': targets, 'external': external, 'unknown': unknown}
    return {'effect': analysis['effect'], 'targets': targets, 'targets_omitted': omitted,
            'write_scope': scope}


def observe(repo: Path, work: dict | None, raw: dict, host: str, session: str,
            event: str, result: dict) -> str | None:
    if event not in {"pre_tool", "post_tool"}:
        return None
    from scripts.orchestration_policy import enabled as provider_owned
    safety_required = bool(work and provider_owned(work))
    safety_write = False
    try:
        safety_write = safety_required and _effect_details(repo, raw)['effect'] != 'read'
        from scripts.control_context import observe as observe_control
        if result.get('decision') != 'deny':
            observe_control(repo, raw, host, session, event)
        diagnostics_off = settings(repo)["host_observation"] == "off"
        if diagnostics_off and not safety_required:
            return None
        key = call_key(raw, host, session)
        route = binding(repo, raw, host, session) if key else None
        denied = result.get("decision") == "deny"
        failed = bool(raw.get("isError", raw.get("is_error", False)))
        if not route and not denied and not failed and not _meaningful(raw, repo):
            return None
        wid = route["bound_work_id"] if route else work["id"] if work and event == "pre_tool" else "_unassigned"
        tool = _event_key(raw, "tool_name", "toolName", "toolname", "tool", "name")[:100]
        details = ({key: route[key] for key in ('effect', 'targets', 'targets_omitted', 'write_scope')}
                   if route and all(key in route for key in ('effect', 'targets', 'targets_omitted', 'write_scope'))
                   else _effect_details(repo, raw))
        if event == "pre_tool" and key and not route:
            route_record = {"event": "tool.bound", "source": "host_observation",
                            "bound_work_id": wid, "host": host, "session_id": session, "tool": tool,
                            "generation": work.get('execution_generation') if work else None, **details}
            if safety_required:
                from scripts.runtime_store import write_record
                write_record(safe_path(repo, '_unassigned', 'bindings', key + '.json'), route_record)
            else:
                _put(repo, "_unassigned", key, route_record)
        identity = (key + ("-pre" if event == "pre_tool" else "-post")) if key else "partial-" + uuid.uuid4().hex
        record = {"event": "gate.denied" if denied else "tool.started" if event == "pre_tool" else "tool.finished",
                  "source": "host_observation", "host": host, "session_id": session or None,
                  "tool_call_id": _event_key(raw, "tool_call_id", "toolCallId", "tool_use_id", "call_id") or None,
                  "tool": tool, "coverage": "correlated" if key and (event == "pre_tool" or route) else "partial",
                  "decision": result.get("decision"), "is_error": failed if event == "post_tool" else None,
                  **details}
        payload = raw.get('input') or raw.get('tool_input') or raw.get('arguments') or {}
        if isinstance(payload, dict) and payload.get('async') is True:
            record['async'] = True
        record['generation'] = (work.get('execution_generation') if work else None) if event == 'pre_tool' else route.get('generation') if route else None
        if raw.get('runtime_state') in {'running', 'outcome_unknown', 'finished'}:
            record['runtime_state'] = raw['runtime_state']
        code = raw.get("exit_code", raw.get("exitCode"))
        if isinstance(code, int) and not isinstance(code, bool):
            record["exit_code"] = code
        if denied:
            match = re.match(r"(?:CAO:\s*)?([A-Z][A-Z0-9_]{2,})\b", result.get("reason", ""))
            record["reason_code"] = match.group(1) if match else "CAO_GATE_DENIED"
            record["reason"] = result.get("reason", "")[:2000]
        if safety_required and record.get('effect') != 'read' and not denied and wid != '_unassigned':
            # Minimal writer facts are coordination state, not optional telemetry.
            # Retain them even if diagnostics are disabled or their quota is full.
            from scripts.cao_work_store import _append_lifecycle_event
            safety_identity = identity + ('-' + record['runtime_state'] if key and event == 'post_tool' and record.get('runtime_state') else '')
            _append_lifecycle_event(repo, {**record, 'work_item_id': wid, 'event_id': safety_identity,
                                          'idempotency_key': safety_identity, 'occurred_at': time.time()})
        if not diagnostics_off:
            try:
                _put(repo, wid, identity, record)
            except (ValueError, OSError, RuntimeError):
                return 'CAO_RUNTIME_OBSERVATION_FAILED: optional diagnostics unavailable; coordination facts and decision preserved'
        return ('CAO_RUNTIME_CORRELATION_MISSING: inspect observation ' + identity
                + '; no Host call identity was supplied.' if event == 'pre_tool' and safety_write and not key else None)
    except (ValueError, OSError, RuntimeError):
        if safety_write and event == 'pre_tool' and result.get('decision') != 'deny':
            result.update(decision='deny', reason='RUNTIME_WRITER_ACCOUNTING_UNAVAILABLE: restore coordination storage before starting a writer; reads and control commands remain available.')
        # Keep the original authorization decision and avoid publishing payloads.
        return "CAO_RUNTIME_OBSERVATION_FAILED: diagnostic recording unavailable; gate decision unchanged"
