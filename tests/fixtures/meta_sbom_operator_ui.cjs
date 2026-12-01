const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const harness = fs.readFileSync(path.join(__dirname, 'r13_self_model_ui.cjs'), 'utf8');
const {document, Element} = Function('require', '__dirname', harness.slice(0, harness.indexOf('const catalog=')) +
  '\nasync function settle() {}\nreturn {document, Element};')(require, __dirname);
Object.defineProperties(Element.prototype, {
  firstElementChild: {get() { return this.children[0]; }},
  childElementCount: {get() { return this.children.length; }},
});
Element.prototype.select = function () {
  this.selectionStart = 0;
  this.selectionEnd = this.value.length;
};

async function exerciseDecision() {
  const navigator = {clipboard: {async writeText(text) { copied.push(text); }}};
  const copied = [];
  const context = vm.createContext({document, navigator, URLSearchParams});
  const source = fs.readFileSync(path.join(__dirname, '../../src/lion_studio/web/meta-sbom.js'), 'utf8');
  vm.runInContext(source.replace(/^export /gm, ''), context);
  const digest = '2'.repeat(64);
  const snapshot = {protected: true, paused: false, generation: 11, events: [], requests: [
    {state: 'PENDING', path: 'other.py', digest: '1'.repeat(64)},
    {state: 'PENDING', path: 'main.py', digest},
  ]};
  const reads = [], writes = [];
  const panel = context.createMetaSbomPanel(async (route, body, options) => {
    if (body === undefined) {
      assert.equal(route, '/api/meta-sbom/status');
      reads.push(route);
      return structuredClone(snapshot);
    }
    assert.equal(route, '/api/meta-sbom/control');
    writes.push(structuredClone({body, options}));
    snapshot.requests[1].state = 'APPROVED';
    snapshot.generation++;
    return structuredClone(snapshot);
  });
  document.body.append(panel.element);
  await panel.refresh();
  const request = panel.element.querySelectorAll('.meta-request').find(card => card.textContent.includes('main.py'));
  const byLabel = (root, label) => {
    const control = root.querySelectorAll('button').find(node => node.textContent === label);
    assert.ok(control, label);
    return control;
  };
  await byLabel(request, 'Zatwierdź wniosek').click();
  const form = panel.element.querySelector('form');
  assert.ok(form.textContent.includes('Ręczne generowanie kodu'));
  const command = form.querySelector('textarea');
  assert.ok(command.readOnly || command.hasAttribute('readonly'));
  assert.ok(command.value.includes('meta_sbom_control.py'));
  assert.ok(command.value.endsWith('web-code approve --digest ' + digest + ' --generation 11'));
  assert.ok(!command.value.includes(snapshot.requests[0].digest));
  const copy = byLabel(form, 'Kopiuj polecenie');
  assert.equal(copy.type, 'button');
  await copy.click();
  assert.deepEqual(copied, [command.value]);
  navigator.clipboard.writeText = async () => { throw Error('Clipboard unavailable'); };
  await copy.click();
  assert.equal(document.activeElement, command);
  assert.equal(command.value.slice(command.selectionStart, command.selectionEnd), command.value);
  assert.equal(command.selectionEnd, command.value.length);

  const secret = form.querySelector('input');
  const confirm = byLabel(form, 'Potwierdź decyzję');
  assert.equal(secret.type, 'password');
  assert.equal(confirm.type, 'submit');
  assert.equal(confirm.disabled, true);
  await form.fire('submit');
  const key = 'x'.repeat(43);
  secret.value = key;
  await secret.fire('input');
  assert.equal(confirm.disabled, false);
  assert.equal(reads.length, 1);
  assert.equal(writes.length, 0);
  await form.fire('submit');
  assert.deepEqual(writes, [{body: {action: 'approve', expected_generation: 11, digest},
                            options: {metaOperatorKey: key}}]);
  assert.equal(reads.length, 2);
  assert.equal(secret.value, '');
  assert.equal(panel.element.querySelector('form'), null);
  panel.dispose();
}

exerciseDecision().catch(error => { console.error(error); process.exitCode = 1; });
