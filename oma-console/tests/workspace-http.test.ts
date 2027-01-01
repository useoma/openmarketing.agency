import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { Socket } from 'node:net';
import { test } from 'node:test';
import { loadAgentWorkspace, workspaceRequest, workspaceStream } from '../lib/server/agent/agent-workspace';
import { confirmOnboarding } from '../lib/server/onboarding/onboarding-progress';

const token = 'a'.repeat(64);

test('workspace JSON, conflicts and streaming go over HTTP with the service bearer token', async (t) => {
  const requests: [string | undefined, string | undefined, string | undefined, string][] = [];
  let supportsPausedOnboarding = true;
  const server = createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk);
    requests.push([req.method, req.url, req.headers.authorization, Buffer.concat(chunks).toString()]);
    if (req.url === '/workspace/onboarding/confirm') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ state: 'ready', cards: [], campaignIds: ['demo'], confirmed: true,
        provisioningComplete: false, provisioningFailed: false,
        ...(supportsPausedOnboarding ? { startCampaigns: false } : {}) }));
      return;
    }
    if (req.url === '/workspace/documents/layout') {
      res.writeHead(200, { 'Content-Type': 'application/x-ndjson' });
      res.write('{"type":"del');
      res.end('ta","text":"hello"}\n{"type":"done"}\n');
      return;
    }
    res.writeHead(req.method === 'PUT' ? 409 : 200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(req.method === 'PUT' ? { message: 'Revision conflict' } : { revision: 'saved' }));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => { server.close(); });
  const address = server.address();
  assert(address && typeof address !== 'string');
  const previous = { url: process.env.OMA_WORKSPACE_URL, key: process.env.OMA_WORKSPACE_API_KEY };
  t.after(() => {
    if (previous.url === undefined) delete process.env.OMA_WORKSPACE_URL; else process.env.OMA_WORKSPACE_URL = previous.url;
    if (previous.key === undefined) delete process.env.OMA_WORKSPACE_API_KEY; else process.env.OMA_WORKSPACE_API_KEY = previous.key;
  });
  process.env.OMA_WORKSPACE_URL = `http://127.0.0.1:${address.port}`;
  process.env.OMA_WORKSPACE_API_KEY = token;
  assert.deepEqual(await workspaceRequest('/workspace'), { revision: 'saved' });
  await assert.rejects(workspaceRequest('/workspace/campaigns/demo/config', { revision: 'old' }), { status: 409, message: 'Revision conflict' });
  const events: unknown[] = [];
  await workspaceStream('/workspace/documents/layout', { input: 'draft' }, event => events.push(event));
  assert.deepEqual(events, [{ type: 'delta', text: 'hello' }, { type: 'done' }]);
  await confirmOnboarding();
  // Unticked campaigns are named only when there are some; an agent that keeps one of them is refused.
  await confirmOnboarding(['social']);
  await assert.rejects(confirmOnboarding(['demo']), /kept campaigns you left out/);
  supportsPausedOnboarding = false;
  await assert.rejects(confirmOnboarding(), /did not confirm paused campaign setup/);
  assert.deepEqual(requests.slice(3).map(([method, path, , body]) => [method, path, JSON.parse(body)]), [
    ['POST', '/workspace/onboarding/confirm', { startCampaigns: false }],
    ['POST', '/workspace/onboarding/confirm', { startCampaigns: false, leaveOut: ['social'] }],
    ['POST', '/workspace/onboarding/confirm', { startCampaigns: false, leaveOut: ['demo'] }],
    ['POST', '/workspace/onboarding/confirm', { startCampaigns: false }],
  ]);
  delete process.env.OMA_WORKSPACE_API_KEY;
  await assert.rejects(workspaceRequest('/workspace'), { status: 503 });
  assert.equal(requests.length, 7);
  assert(requests.every(([, , authorization]) => authorization === `Bearer ${token}`));
  assert.deepEqual(requests.slice(0, 3).map(([method]) => method), ['GET', 'PUT', 'POST']);
  assert.match((await loadAgentWorkspace()).error ?? '', /workspace/i);
});

test('a connection that never opens is given up for a new one, and what was asked arrives once', async (t) => {
  const asked: string[] = [];
  const server = createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk);
    asked.push(`${req.method} ${req.url} ${Buffer.concat(chunks).toString()}`);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end('{"saved":true}');
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const previous = { url: process.env.OMA_WORKSPACE_URL, key: process.env.OMA_WORKSPACE_API_KEY };
  t.after(() => {
    server.close();
    if (previous.url === undefined) delete process.env.OMA_WORKSPACE_URL; else process.env.OMA_WORKSPACE_URL = previous.url;
    if (previous.key === undefined) delete process.env.OMA_WORKSPACE_API_KEY; else process.env.OMA_WORKSPACE_API_KEY = previous.key;
  });
  process.env.OMA_WORKSPACE_URL = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
  process.env.OMA_WORKSPACE_API_KEY = token;
  // As when Docker on a Mac loses the connection: it goes on opening, without an answer or an error.
  const connect = Socket.prototype.connect as (...args: unknown[]) => Socket;
  let tries = 0;
  t.mock.method(Socket.prototype, 'connect', function (this: Socket, ...args: unknown[]) {
    tries += 1;
    return tries === 1 ? Object.assign(this, { connecting: true }) : connect.apply(this, args);
  });
  assert.deepEqual(await workspaceRequest('/workspace/onboarding/setup', { campaignId: 'blog' }, 'POST'), { saved: true });
  assert.equal(tries, 2);
  assert.deepEqual(asked, ['POST /workspace/onboarding/setup {"campaignId":"blog"}']);
});
