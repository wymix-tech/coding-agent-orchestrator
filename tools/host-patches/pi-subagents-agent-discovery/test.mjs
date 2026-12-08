import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import test from 'node:test';

const root = process.env.PI_SUBAGENTS_ROOT || '/private/tmp/cao-agent-discovery/staged';
function activation(relative, advertised, available = true) {
  let source = readFileSync(path.join(root, relative), 'utf8');
  if (relative.startsWith('bundle/')) {
    source = source.slice(source.indexOf('var LOADER_NAME ='), source.indexOf('// src/extension/active-runs-prompt.ts'));
  } else {
    source = source.replace(/^import .*;\n/gm, '').replace('export function ', 'function ');
  }
  let loader;
  const active = ['read'];
  const pi = { getAllTools: () => available ? [{name: 'subagent'}] : [], getActiveTools: () => active,
    setActiveTools: names => active.splice(0, active.length, ...names), on: () => {} };
  const context = vm.createContext({ Type: {Object: () => ({})}, MODEL_ONLY_TOOL: {},
    registerPinnedTool: (_pi, tool) => { loader = tool; }, waitToolName: () => 'bg_wait',
    SUPERVISOR_NAME: 'contact_supervisor', PARENT_SUPERVISOR_NAME: 'subagent_supervisor',
    CONTACT_SUPERVISOR_TOOL_NAME: 'contact_supervisor', NATIVE_SUPERVISOR_TOOL_NAME: 'subagent_supervisor',
    DEFAULT_WAIT_TOOL_NAME: 'bg_wait', listBackgroundWorkProviders: () => [] });
  vm.runInContext(source + '\nglobalThis.activate = registerSubagentToolActivation;', context);
  context.activate(pi, { advertisedPrompt: () => advertised });
  return loader;
}

for (const file of ['src/extension/tool-activation.js', 'bundle/chunk-4PM6RDE5.js']) {
  test(`${file}: empty advertisement directs discovery before launch`, async () => {
    const loader = activation(file);
    const result = await loader.execute();
    assert.equal(result.isError, undefined);
    const text = result.content[0].text;
    assert.match(text, /action:\s*'list'/);
    assert.match(text, /registered.*name/i);
    assert.match(text, /host.*model/i);
    assert.doesNotMatch(text, /call it now/);
    assert.match(loader.description, /registered.*name/i);
  });
  test(`${file}: preserves advertised names without creating a pi agent`, async () => {
    const result = await activation(file, '<name>custom-writer</name>').execute();
    assert.match(result.content[0].text, /<name>custom-writer<\/name>/);
    assert.doesNotMatch(result.content[0].text, /agent:\s*['"]pi['"]/);
  });
  test(`${file}: unavailable tool remains unavailable`, async () => {
    const result = await activation(file, undefined, false).execute();
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /Cannot enable unavailable/);
  });
}

for (const file of ['src/extension/tool-description.js', 'bundle/chunk-4PM6RDE5.js']) {
  test(`${file}: mandatory guidance distinguishes host from registered agent`, () => {
    const source = readFileSync(path.join(root, file), 'utf8');
    const guidance = source.slice(source.indexOf('SAFETY-CRITICAL SUBAGENT GUIDANCE:'), source.indexOf('const scriptCalls') > 0 ? source.indexOf('const scriptCalls') : source.indexOf('var scriptCalls'));
    assert.match(guidance, /action:\s*'list'/);
    assert.match(guidance, /host.*model/i);
  });
}
