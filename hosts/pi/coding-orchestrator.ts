import type { AgentEndEvent, ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { openSync, readSync, closeSync } from "node:fs";
import { enrollment, offlineAllowed } from "./internal/failure-policy.ts";
import { createContextPresentation } from "./internal/context-presentation.ts";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
type CaoReply = { continuation?: { turn_id: string; reason: string; instruction: string }; decision?: "allow" | "deny"; additional_context?: string; reason?: string; diagnostic?: string };
type Invocation = { code: number | null; out: string; error?: string; missing?: boolean };

function invoke(command: string, args: string[], input: string, cwd: string): Promise<Invocation> {
  return new Promise(resolve => {
    const child = spawn(command, args, { cwd, stdio: ["pipe", "pipe", "pipe"], detached: process.platform !== "win32" });
    let out = "", err = "", failure = "";
    function abort(reason: string) {
      if (failure) {
        return;
      }
      failure = reason;
      clearTimeout(timer);
      // POSIX descendants can retain pipes after their parent exits; kill the owned group.
      if (process.platform !== "win32" && child.pid) {
        try { process.kill(-child.pid, "SIGKILL"); } catch { child.kill("SIGKILL"); }
      } else {
        if (child.pid && process.platform === "win32") {
          spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" }).on("error", () => {});
        }
        child.kill("SIGKILL");
      }
      child.stdin.destroy(); child.stdout.destroy(); child.stderr.destroy();
      // Do not depend on 'close': inherited pipes must not extend the deadline.
      resolve({ code: null, out: "", error: reason });
    }
    const timer = setTimeout(() => abort("CAO_TIMEOUT"), 8000);
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", chunk => {
      if (failure) {
        return;
      }
      out += chunk;
      if (Buffer.byteLength(out) > 262144) {
        abort("CAO_OUTPUT_LIMIT");
      }
    });
    child.stderr.on("data", chunk => { err = (err + chunk).slice(-4000); });
    child.on("error", error => {
      clearTimeout(timer);
      resolve({ code: null, out: "", error: error.message,
        missing: (error as NodeJS.ErrnoException).code === "ENOENT" });
    });
    child.on("close", code => {
      clearTimeout(timer);
      resolve({ code, out, error: failure || (code !== 0 ? err || `CAO_EXIT_${code}` : undefined) });
    });
    child.stdin.on("error", () => {});
    child.stdin.end(input);
  });
}

async function callCao(event: string, payload: object, cwd: string): Promise<CaoReply> {
  const args = ["host-event", "--repo", cwd, "--host", "pi"];
  const input = JSON.stringify({ cwd, ...payload, event });
  const localRoot = path.join(cwd, ".agents/skills/coding-agent-orchestrator");
  const result = await invoke("sh", [path.join(localRoot, "cao"), ...args], input, cwd);
  if (result.error || result.code !== 0) {
    let detail = result.error || "CAO_UNAVAILABLE";
    try {
      const error = JSON.parse(result.out).error;
      if (typeof error === "string") {
        detail = error.slice(-4000);
      }
    } catch { /* Non-JSON transport errors retain their bounded diagnostic. */ }
    return { diagnostic: detail };
  }
  try {
    const value = JSON.parse(result.out);
    if (!value || typeof value !== "object" || Array.isArray(value)
      || !["allow", "deny"].includes(value.decision)
      || ["additional_context", "reason", "diagnostic"].some(key => value[key] !== undefined && typeof value[key] !== "string")) {
      throw Error("CAO_PROTOCOL_INVALID");
    }
    if (value.continuation !== undefined && (!value.continuation || typeof value.continuation !== 'object'
      || ['turn_id', 'reason', 'instruction'].some(key => typeof value.continuation[key] !== 'string'))) {
      throw Error('CAO_PROTOCOL_INVALID');
    }
    return value as CaoReply;
  } catch { return { diagnostic: "CAO_PROTOCOL_INVALID" }; }
}

function lastAssistantMessage(event: AgentEndEvent): string {
  for (const message of [...event.messages].reverse()) {
    if (message.role === "assistant") {
      return message.content.filter(content => content.type === "text").map(content => content.text).join("\n");
    }
  }
  return "";
}

function nativeSessionId(ctx: ExtensionContext): string {
  return ctx.sessionManager.getSessionId();
}

function sessionLineage(ctx: ExtensionContext): { kind: "primary" | "subagent"; parent_session_id?: string; subagent_id?: string } {
  // Read host session metadata, never the prompt or the agent's task text.
  const manager = ctx.sessionManager as unknown as { getHeader?: () => { parentSession?: string } | null };
  const parentFile = manager.getHeader?.()?.parentSession;
  // Detached pi-subagents runners advertise their child role even when an old
  // session archive has no parentSession header. Never treat them as primary.
  const runnerChild = process.env.PI_SUBAGENT_CHILD === "1";
  if (!parentFile && !runnerChild) {
    return { kind: "primary" };
  }
  let parent: string | undefined;
  let fd: number | undefined;
  try {
    if (!parentFile) {
      throw Error("No parent archive");
    }
    fd = openSync(path.resolve(ctx.cwd, parentFile), "r");
    const buffer = Buffer.alloc(8192);
    const count = readSync(fd, buffer, 0, buffer.length, 0);
    const header = JSON.parse(buffer.subarray(0, count).toString("utf8").split("\n", 1)[0]);
    if (header.type === "session" && typeof header.id === "string") {
      parent = header.id;
    }
  } catch { /* Still a child when a parent archive is missing; never upgrade it. */ }
  finally {
    if (fd !== undefined) {
      closeSync(fd);
    }
  }
  if (!parent && runnerChild) {
    parent = process.env.PI_SUBAGENT_PARENT_SESSION;
  }
  return { kind: "subagent", subagent_id: nativeSessionId(ctx), ...(parent ? { parent_session_id: parent } : {}) };
}

export default function (pi: ExtensionAPI) {
  // Child shell tools inherit bounded navigation output; --full-json is explicit.
  process.env.CAO_OUTPUT_MODE ??= 'agent';
  const presentation = createContextPresentation(pi);
  const diagnostics = new Set<string>(), reminders = new Set<string>(), continued = new Set<string>();
  const userTurns = new Map<string, string>(), waiting = new Set<string>();
  const managed = new Set<string>(), managedSessions = new Set<string>();

  async function request(event: string, payload: object, ctx: ExtensionContext): Promise<CaoReply> {
    const id = nativeSessionId(ctx);
    if (enrollment(ctx.cwd) !== "disabled") {
      managed.add(path.resolve(ctx.cwd));
      managedSessions.add(id);
    }
    const lineage = sessionLineage(ctx);
    const mapped = lineage.kind === "subagent" ? ({ session_start: "subagent_start", session_end: "subagent_stop" } as Record<string, string>)[event] || event : event;
    const hostTools = typeof pi.getActiveTools === "function" ? pi.getActiveTools()
      : typeof pi.getAllTools === "function" ? pi.getAllTools().map(tool => tool.name) : undefined;
    const result = await callCao(mapped, { user_turn_id: userTurns.get(id), ...payload, ...lineage, session_id: id,
      native_session_file: (ctx.sessionManager as unknown as { getSessionFile?: () => string | undefined }).getSessionFile?.(),
      host_tools: hostTools, model: ctx.model?.id, provider: ctx.model?.provider }, ctx.cwd);
    presentation.show(result, ctx);
    if (result.diagnostic) {
      const key = JSON.stringify([id, result.diagnostic]);
      if (!diagnostics.has(key)) {
        diagnostics.add(key);
        if (ctx.hasUI) {
          const code = result.diagnostic.match(/^[A-Z][A-Z0-9_]+\b/)?.[0].slice(0, 64) || "Backend error";
          ctx.ui.notify(`[CAO] ${code}. Details: /cao-context`, "warning");
        } else {
          process.stderr.write(`[CAO] ${result.diagnostic}\n`);
        }
      }
    }
    return result;
  }

  function remind(result: CaoReply, ctx: ExtensionContext) {
    if (!result.additional_context) {
      return;
    }
    const key = JSON.stringify([nativeSessionId(ctx), result.additional_context]);
    if (reminders.has(key)) {
      return;
    }
    reminders.add(key);
    pi.sendMessage({ customType: "coding-agent-orchestrator", content: result.additional_context, display: false },
      { triggerTurn: false, deliverAs: "steer" });
  }

  pi.on("session_start", async (event, ctx) => {
    diagnostics.clear(); reminders.clear(); continued.clear(); userTurns.clear(); waiting.clear();
    presentation.reset(ctx);
    remind(await request("session_start", event, ctx), ctx);
  });

  pi.on("input", async (event, ctx) => {
    const id = nativeSessionId(ctx);
    // Only genuine user input starts a new correction budget. Extension messages
    // invalidate automatic execution rather than granting a fresh budget.
    if (event.source === 'interactive' || event.source === 'rpc') {
      userTurns.set(id, randomUUID());
      continued.delete(id);
    } else {
      userTurns.delete(id);
    }
    reminders.clear();
    if (event.source === 'interactive' || event.source === 'rpc') {
      await request('prompt_submit', { prompt: event.text }, ctx);
    } else {
      await request('input_invalidated', {}, ctx);
    }
    return { action: 'continue' as const };
  });

  pi.on('ui_prompt_start', (_event, ctx) => { waiting.add(nativeSessionId(ctx)); });
  pi.on('ui_prompt_end', (_event, ctx) => { waiting.delete(nativeSessionId(ctx)); });

  pi.on("before_agent_start", async (event, ctx) => {
    if (!userTurns.has(nativeSessionId(ctx))) continued.delete(nativeSessionId(ctx));
    reminders.clear();
    const result = await request("prompt_submit", { ...event, prompt_is_context: true }, ctx);
    if (result.additional_context) {
      return { message: { customType: "coding-agent-orchestrator", content: result.additional_context, display: false } };
    }
  });

  pi.on("tool_call", async (event, ctx) => {
    const result = await request("pre_tool", event, ctx);
    remind(result, ctx);
    if (result.decision === "deny") {
      return { block: true, reason: result.reason };
    }
    if (result.decision !== "allow") {
      const enabled = managedSessions.has(nativeSessionId(ctx)) || managed.has(path.resolve(ctx.cwd)) || enrollment(ctx.cwd) !== "disabled";
      if (!enabled || offlineAllowed(event, ROOT)) {
        return;
      }
      const reason = `[CAO] GATE_UNAVAILABLE: ${result.diagnostic || "missing decision"}. ` +
        "Operation blocked because CAO could not authorize it. Use the read tool to inspect state, " +
        "or exact `cao diagnose` (without cd/chaining) / `cao host status --host pi` commands (the bundled absolute launcher is also supported). " +
        "Parent communication and subagent status remain available. " +
        "For lock contention, wait for the owner to finish and retry; do not delete state.lock. " +
        "Restore the CLI/dependencies or run exact `cao host install --host pi` to repair host wiring, then retry. " +
        "For SNAPSHOT_* errors inspect the named path and declared build outputs; restarting alone does not repair scope. " +
        "Resume the current SDD repair/test loop after recovery; do not advance to CAO verification before native completion. " +
        "Protocol/output failures require inspecting the CLI diagnostic; do not bypass the gate.";
      presentation.show({ additional_context: reason, diagnostic: result.diagnostic, decision: "deny" }, ctx);
      remind({ additional_context: reason }, ctx);
      return { block: true, reason };
    }
  });

  pi.on("tool_result", async (event, ctx) => {
    // Guidance is a separate context message: preserve content, details and structuredContent.
    remind(await request("post_tool", event, ctx), ctx);
  });

  pi.on("agent_end", async (event, ctx) => {
    const assistant = [...event.messages].reverse().find(message => message.role === 'assistant');
    const stop = assistant?.role === 'assistant' ? assistant.stopReason : undefined;
    const outcome = stop === 'aborted' || stop === 'error' ? stop : stop === 'stop' ? 'completed' : undefined;
    const unfinished = assistant?.role === 'assistant' && (outcome === 'aborted' || outcome === 'error')
      ? assistant.content.filter(block => block.type === 'toolCall').slice(0, 20).map(block => ({
        toolName: block.name, toolCallId: block.id,
        input: typeof block.arguments?.path === 'string' && block.arguments.path.length < 4096
          ? { path: block.arguments.path } : {},
      })) : undefined;
    remind(await request("turn_end", { last_assistant_message: lastAssistantMessage(event), outcome,
      unfinished_calls: unfinished }, ctx), ctx);
  });

  pi.on('agent_settled', async (event, ctx) => {
    // Aborted runs skip before_settle; observe the final fact without restarting.
    if (event.aborted) {
      remind(await request('turn_end', { outcome: 'aborted' }, ctx), ctx);
    }
  });

  pi.on("agent_before_settle", async (event, ctx) => {
    const id = nativeSessionId(ctx);
    const canContinue = event.context.canContinue && event.outcome === 'completed'
      && !waiting.has(id) && !event.continue && !(event.context.pendingMessages?.length);
    const result = await request("before_settle", { can_continue: canContinue,
      waiting_for_input: waiting.has(id), outcome: event.outcome }, ctx);
    remind(result, ctx);
    const correction = result.continuation;
    const suggested = correction && correction.turn_id === userTurns.get(id);
    if ((result.decision === "deny" || suggested) && canContinue && !continued.has(id)) {
      continued.add(id);
      return { entries: [{ type: "custom_message" as const, customType: "coding-agent-orchestrator",
        content: suggested ? correction.instruction : result.reason || "CAO requires correction", display: false }], continue: true };
    }
  });

  pi.on('session_compact', async (_event, ctx) => {
    reminders.clear();
    remind(await request('after_compact', {}, ctx), ctx);
  });

  pi.on("session_before_compact", async (_event, ctx) => {
    remind(await request("before_compact", {}, ctx), ctx);
  });

  pi.on("session_before_switch", async (_event, ctx) => {
    remind(await request("before_transfer", {}, ctx), ctx);
  });

  pi.on("session_before_fork", async (_event, ctx) => {
    remind(await request("before_transfer", {}, ctx), ctx);
  });

  pi.on("session_shutdown", async (event, ctx) => {
    await request("session_end", { reason: event.reason }, ctx);
    presentation.reset(ctx);
    diagnostics.clear(); reminders.clear(); continued.clear(); userTurns.clear(); waiting.clear();
  });
}
