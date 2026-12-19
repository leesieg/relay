// One Relay job attempt. No built-in providers, workspace discovery, or coding tools.
import { createInterface } from 'node:readline';
import { runAgentLoop, runAgentLoopContinue, runToolCall } from '@earendil-works/pi-agent-core';
import { createAssistantMessageEventStream } from '@earendil-works/pi-ai';
import pkg from '@earendil-works/pi-agent-core/package.json' with { type: 'json' };

const version = pkg.version;
const text = text => ({ type: 'text', text });
const send = value => process.stdout.write(JSON.stringify(value) + '\n');

// Pi owns the transcript. The system prompt, credentials, and data disclosure
// policy stay with Relay's gateway, including on subsequent model requests.
function toGateway(message) {
  if (message.role === 'user') return { role: 'user', content: message.content };
  if (message.role === 'toolResult') return {
    role: 'tool', tool_call_id: message.toolCallId, name: message.toolName,
    content: message.content[0].text,
  };
  const call = message.content[0];
  if (message.role !== 'assistant' || call.type !== 'toolCall') throw Error();
  return { role: 'assistant', content: null, tool_calls: [{
    id: call.id, type: 'function',
    function: { name: call.name, arguments: JSON.stringify(call.arguments) },
  }] };
}

async function drive(start, request) {
  let terminal, checkpoint;
  const model = { id: start.model, provider: 'relay', api: 'openai-completions' };
  const tools = start.tools.map(({ function: spec }) => ({
    ...spec, label: spec.name,
    async execute(id, args) {
      const reply = await request({ type: 'tool', id, name: spec.name, args });
      if (reply.status === 'pause' || reply.status === 'done') {
        terminal = reply.status;
        return { content: [], terminate: true };
      }
      if (reply.status !== 'receipt') throw Error();
      active = active.filter(t => reply.allowed.includes(t.name));
      return { content: [text(JSON.stringify(reply.receipt))], isError: !reply.receipt.ok,
        details: { relayReceipt: true } };
    },
  }));
  let active = tools;
  async function streamFn(_, { messages }) {
    const input = messages.filter(m => m.role !== 'system').map(toGateway);
    const { block, inputTokens, outputTokens } = await request({ type: 'model', messages: input });
    const stopReason = block.type === 'toolCall' ? 'toolUse' : 'stop';
    const stream = createAssistantMessageEventStream();
    const usage = { input: inputTokens, output: outputTokens, totalTokens: inputTokens + outputTokens,
      cacheRead: 0, cacheWrite: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } };
    stream.push({ type: 'done', reason: stopReason, message: {
      role: 'assistant', api: model.api, provider: model.provider, model: model.id,
      timestamp: Date.now(), content: [block], stopReason, usage,
    } });
    stream.end();
    return stream;
  }
  const config = {
    model, toolExecution: 'sequential', convertToLlm: messages => messages,
    prepareNextTurn: ({ context }) => ({ context: { ...context, tools: active } }),
    finishTurn({ message, toolResults, context }) {
      if (message.stopReason === 'stop') terminal = 'done';
      else if (message.stopReason !== 'toolUse' || toolResults.length !== 1 ||
               (toolResults[0].isError && !toolResults[0].details?.relayReceipt)) {
        throw Error(); // Pi rejected a call or a callback failed. Never retry it.
      }
      if (terminal === 'pause') {
        // Drop the placeholder result. The pending assistant call has no effect yet.
        checkpoint = context.messages.slice(0, -1).filter(m => m.role !== 'system');
      }
      if (terminal) return { action: 'end' };
    },
  };
  const emit = () => {};
  const context = { messages: start.checkpoint ?? [], tools };
  if (start.checkpoint) {
    const assistantMessage = context.messages.at(-1);
    const call = assistantMessage.content[0];
    const { result, isError } = await runToolCall(call, { tools, context, assistantMessage });
    if (terminal || (isError && !result.details?.relayReceipt)) throw Error();
    context.messages.push({ role: 'toolResult', toolCallId: call.id, toolName: call.name,
      content: result.content, isError, timestamp: Date.now() });
    context.tools = active;
    await runAgentLoopContinue(context, config, emit, undefined, streamFn);
  } else {
    await runAgentLoop([{ role: 'user', content: start.task, timestamp: Date.now() }],
      context, config, emit, undefined, streamFn);
  }
  if (!terminal) throw Error();
  send({ type: terminal, checkpoint });
}

async function main() {
  send({ type: 'ready', version });
  if (process.argv[2] === '--check') return;
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
  const entries = lines[Symbol.asyncIterator]();
  async function read() {
    const { value, done } = await entries.next();
    if (done) throw Error();
    return JSON.parse(value);
  }
  try {
    await drive(await read(), async msg => { send(msg); return read(); });
  } finally {
    lines.close();
    process.stdin.pause();
  }
}

// Never print model arguments, prompts, or library exceptions.
main().catch(() => { process.exitCode = 1; });
