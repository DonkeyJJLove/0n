'use strict';
// Real Node session-control producer behind loopback HTTP; only native window
// and WebContents are controlled. No SaaS navigation, model or connector call.
const http = require('node:http');
const path = require('node:path');
const {createSessionControl} = require(path.resolve(__dirname, '../../tools/browser_bridge/session-control.cjs'));
const projectUrl = 'https://chatgpt.com/g/g-p-contract-lion/project';
const mutation = process.argv[2] || 'none';
let url = projectUrl;
const observations = {navigation: [], selected: 0, shown: 0, focused: 0, requests: []};
const consumer = {enabled: false, running: false, dispatchMap: {}};
const control = createSessionControl({
  browser: {inspect: async () => ({state: 'COMPOSER_OBSERVED_MCP_UNVERIFIED'})},
  contents: {isDestroyed: () => false, getURL: () => url,
    loadURL: async target => {observations.navigation.push(target); url = target;}},
  window: {isDestroyed: () => false, show: () => observations.shown++, focus: () => observations.focused++},
  selectSaaS: () => observations.selected++, projectUrl, consumer,
  now: () => '2026-10-20T08:00:00.000Z',
});
const mutate = value => {
  const changes = {
    wrong_target: {target: 'login'}, wrong_schema: {schema: 'unrelated.schema/v1'},
    wrong_authority: {authority_effect: 'EXECUTE'}, queue_enabled: {automatic_queue_dispatch: true},
    hidden_send: {external_send_count: 1}, hidden_send_boolean: {external_send_count: false}, wrong_status: {status: 'DONE'},
    missing_operator: {operator_login_required: false},
  };
  return {...value, ...(changes[mutation] || {})};
};
const server = http.createServer(async (request, response) => {
  const send = (status, value) => {
    const raw = JSON.stringify(value);
    response.writeHead(status, {'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(raw)});
    response.end(raw);
  };
  if (request.headers['x-lion-token'] !== 'canonical-session-contract-token') return send(401, {error: 'AUTH_REQUIRED'});
  observations.requests.push({method: request.method, path: request.url});
  try {
    if (request.method === 'GET' && request.url === '/v1/canonical/status') return send(200, {
      schema: 'lion.canonical-saas-dispatch-status/v1', protocol: 'lion.canonical-saas-dispatch-once/v1',
      turn_lookup_revision: 'EXACT_REQUEST_TURN_RESOLUTION_V1', consumer_enabled: false,
      automatic_queue_dispatch: false, send_budget: 1, unresolved_count: 0,
      source_sha256: 'a'.repeat(64), authority_effect: 'NONE',
    });
    if (request.method === 'GET' && request.url === '/v1/session/status') return send(200, await control.observe());
    if (request.method === 'GET' && request.url === '/fixture/observations') return send(200, observations);
    if (request.method === 'POST' && request.url === '/v1/session/open') {
      let raw = ''; for await (const chunk of request) raw += chunk;
      return send(202, mutate(await control.open(JSON.parse(raw))));
    }
    return send(404, {error: 'ROUTE_NOT_FOUND'});
  } catch (error) {return send(409, {error: error.message});}
});
server.listen(0, '127.0.0.1', () => process.stdout.write(JSON.stringify({port: server.address().port}) + '\n'));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
