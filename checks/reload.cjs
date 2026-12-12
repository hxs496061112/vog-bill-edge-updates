'use strict';

// Offline regression checks for the extension side of Edge's native update protocol.
// The native host's signature and package verification are outside this mock.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');

const directory = process.argv[2];
if (!directory) throw new Error('Usage: node reload.cjs <extension-directory>');
const read = name => readFileSync(join(directory, name), 'utf8');
const script = read('updates.js');
const manifest = JSON.parse(read('manifest.json'));
const previous = '0.2.38';
const available = '0.2.39';
const target = '0.2.40';
const bridgeTests = [available, target].includes(manifest.version);

function edge(version, hostReply, storage = {}) {
  const calls = {hosts: [], markersAtConnect: [], requests: [], reloads: [], badges: [], writes: []};
  let installed, message;
  const runtime = {
    getManifest: () => ({...manifest, version}),
    getURL: file => 'chrome-extension://mock/' + file,
    onInstalled: {addListener(fn) { installed = fn; }},
    onMessage: {addListener(fn) { message = fn; }},
    reload() {
      calls.reloads.push({marker:storage.appliedVersion, status:storage.updateStatus?.status});
    },
    connectNative(name) {
      calls.hosts.push(name);
      calls.markersAtConnect.push(storage.appliedVersion);
      if (hostReply === 'missing') throw new Error('Host unavailable');
      let receive, disconnected;
      return {
        onMessage: {addListener(fn) { receive = fn; }},
        onDisconnect: {addListener(fn) { disconnected = fn; }},
        disconnect() {},
        postMessage(request) {
          calls.requests.push({...request});
          queueMicrotask(() => {
            if (hostReply === 'disconnect') {
              runtime.lastError = {message:'Host disconnected'};
              disconnected();
              delete runtime.lastError;
            } else {
              receive(hostReply);
            }
          });
        }
      };
    }
  };
  const chrome = {
    runtime,
    storage:{local:{
      async get(key) { return {[key]:storage[key]}; },
      async set(values) {
        Object.assign(storage, values);
        if (values.updateStatus) calls.writes.push(values.updateStatus.status);
      },
      async remove(key) {
        delete storage[key];
      }
    }},
    action:{
      async setBadgeBackgroundColor() {},
      async setBadgeText({text}) { calls.badges.push(text); }
    }
  };
  runInNewContext(script, {chrome}, {filename:'updates.js', timeout:2000});
  assert.equal(typeof installed, 'function');
  assert.equal(typeof message, 'function');
  return {
    calls, storage,
    async load(repeat = false) {
      installed({reason:'update'});
      if (repeat) installed({reason:'update'});
      // Native replies and all mock Chrome operations above finish in microtasks.
      await new Promise(resolve => setImmediate(resolve));
    },
    popup(sender = runtime.getURL('popup.html')) {
      const replies = [];
      const accepted = message({action:'check-update'}, {url:sender}, reply => replies.push(reply.ok));
      return {accepted, replies};
    }
  };
}

test('Windows worker loads the updater and retains native messaging', () => {
  assert.ok(manifest.permissions.includes('nativeMessaging'));
  assert.match(read(manifest.background.service_worker), /importScripts\([^)]*['"]updates\.js['"]/);
});

async function startUpdate() {
  const old = edge(previous, {ok:true,version:available});
  await old.load(true);
  assert.deepEqual(old.calls.hosts, ['com.voghion.bill.updater']);
  assert.deepEqual(old.calls.requests, [{action:'update'}]);
  assert.deepEqual(old.calls.reloads, [{marker:available,status:'checking'}]);
  assert.equal(old.storage.appliedVersion, available);

  return old.storage;
}

if (!bridgeTests) {
  test('0.2.38 reload checks once, saves the 0.2.39 marker, then reloads once', async () => {
    const updated = edge(available, 'missing', await startUpdate());
    await updated.load(true);
    assert.deepEqual(updated.calls.hosts, []);
    assert.deepEqual(updated.calls.reloads, []);
    assert.deepEqual(updated.calls.writes, ['done']);
    assert.deepEqual(updated.calls.badges, ['OK']);
    assert.equal(updated.storage.appliedVersion, null);
    assert.match(updated.storage.updateStatus.text, /已更新至 0\.2\.39/);

    const later = edge(available, {ok:true,version:available}, updated.storage);
    await later.load();
    assert.deepEqual(later.calls.requests, [{action:'update'}]);
    assert.deepEqual(later.calls.reloads, []);
    assert.match(later.storage.updateStatus.text, /当前已是最新版/);
  });
} else {
  async function loadBridge(reply, overlap = false) {
    const bridge = edge(available, reply, await startUpdate());
    const loading = bridge.load(true);
    const popup = overlap ? bridge.popup() : null;
    await loading;
    if (popup) {
      assert.equal(popup.accepted, true);
      assert.deepEqual(popup.replies, [true]);
    }
    assert.deepEqual(bridge.calls.hosts, ['com.voghion.bill.updater']);
    assert.deepEqual(bridge.calls.requests, [{action:'update'}]);
    assert.ok(bridge.calls.markersAtConnect[0] == null, 'clear the bridge marker before checking');
    return bridge;
  }

  test('one initial reload upgrades 0.2.38 through 0.2.39 to 0.2.40 without a popup', async () => {
    const bridge = await loadBridge({ok:true,version:target});
    assert.deepEqual(bridge.calls.reloads, [{marker:target,status:'checking'}]);
    assert.equal(bridge.storage.appliedVersion, target);
    const final = edge(target, 'missing', bridge.storage);
    await final.load(true);
    assert.deepEqual(final.calls.hosts, []);
    assert.deepEqual(final.calls.reloads, []);
    assert.deepEqual(final.calls.writes, ['done']);
    assert.deepEqual(final.calls.badges, ['OK']);
    assert.equal(final.storage.appliedVersion, null);
    assert.ok(final.storage.updateStatus.text.includes(target));
  });

  test('a concurrent popup shares the bridge check and reload', async () => {
    const bridge = await loadBridge({ok:true,version:target}, true);
    assert.deepEqual(bridge.calls.reloads, [{marker:target,status:'checking'}]);
  });

  for (const [name, result, status] of [
    ['same version', {ok:true,version:available}, 'done'],
    ['rollback skip', {ok:true,version:available,skipped:true}, 'done'],
    ['network or validation failure', {ok:false}, 'error'],
    ['lost native connection', 'disconnect', 'error'],
    ['invalid target', {ok:true,version:'invalid'}, 'error']
  ]) {
    test('0.2.39 stops without looping on ' + name, async () => {
      const bridge = await loadBridge(result);
      assert.deepEqual(bridge.calls.reloads, []);
      assert.equal(bridge.storage.appliedVersion, null);
      assert.equal(bridge.storage.updateStatus.status, status);
      assert.equal(bridge.calls.badges.at(-1), status === 'done' ? 'OK' : '!');
      if (result.skipped) assert.match(bridge.storage.updateStatus.text, /回退/);
      const later = edge(available, {ok:true,version:target}, bridge.storage);
      await later.load();
      assert.deepEqual(later.calls.requests, [{action:'update'}]);
      assert.deepEqual(later.calls.reloads, [{marker:target,status:'checking'}]);
    });
  }

  for (const version of [previous, target, '0.2.41']) {
    test(version + ' confirms a matching marker once without another native call', async () => {
      const installed = edge(version, 'missing', {appliedVersion:version});
      await installed.load(true);
      assert.deepEqual(installed.calls.hosts, []);
      assert.deepEqual(installed.calls.reloads, []);
      assert.equal(installed.storage.appliedVersion, null);
      assert.deepEqual(installed.calls.writes, ['done']);
      assert.deepEqual(installed.calls.badges, ['OK']);
      assert.ok(installed.storage.updateStatus.text.includes(version));
    });
  }

  test('0.2.39 rejects a mismatched marker instead of repeating the bridge', async () => {
    const wrong = edge(available, {ok:true,version:target}, {appliedVersion:target});
    await wrong.load();
    assert.deepEqual(wrong.calls.hosts, []);
    assert.deepEqual(wrong.calls.reloads, []);
    assert.equal(wrong.storage.appliedVersion, null);
    assert.equal(wrong.storage.updateStatus.status, 'error');
  });
}

test('a version mismatch stops the reload loop and clears the marker', async () => {
  const current = edge(previous, 'missing', {appliedVersion:available});
  await current.load();
  assert.deepEqual(current.calls.hosts, []);
  assert.deepEqual(current.calls.reloads, []);
  assert.equal(current.storage.appliedVersion, null);
  assert.equal(current.storage.updateStatus.status, 'error');
  assert.match(current.storage.updateStatus.text, /0\.2\.39.*0\.2\.38/);
});

for (const skipped of [false,true]) {
  test(skipped ? 'rollback pin keeps this version' : 'no update is available', async () => {
    const current = edge(previous, {ok:true,version:previous,skipped});
    await current.load();
    assert.deepEqual(current.calls.requests, [{action:'update'}]);
    assert.deepEqual(current.calls.writes, ['checking','done']);
    assert.deepEqual(current.calls.reloads, []);
    assert.equal(current.storage.appliedVersion, null);
    assert.match(current.storage.updateStatus.text, skipped ? /回退/ : /最新版/);
  });
}

for (const [name, result] of [
  ['host rejected the update', {ok:false,version:available}],
  ['missing version', {ok:true}],
  ['malformed version', {ok:true,version:'invalid'}],
  ['empty response', null],
  ['host not installed', 'missing'],
  ['host disconnected', 'disconnect']
]) {
  test(name + ' reports failure without reloading', async () => {
    const current = edge(previous, result);
    await current.load();
    assert.deepEqual(current.calls.hosts, ['com.voghion.bill.updater']);
    assert.deepEqual(current.calls.writes, ['checking','error']);
    assert.deepEqual(current.calls.badges, ['…','!']);
    assert.deepEqual(current.calls.reloads, []);
    assert.equal(current.storage.appliedVersion, null);
    assert.equal(current.storage.updateStatus.status, 'error');
  });
}

test('only the popup may request a check, and it shares an overlapping load', async () => {
  const current = edge(previous, {ok:true,version:previous});
  assert.equal(current.popup('chrome-extension://mock/unrelated.html').accepted, undefined);
  assert.deepEqual(current.calls.hosts, []);
  const loaded = current.load();
  const popup = current.popup();
  await loaded;
  assert.equal(popup.accepted, true);
  assert.deepEqual(popup.replies, [true]);
  assert.deepEqual(current.calls.requests, [{action:'update'}]);
  assert.deepEqual(current.calls.reloads, []);
});
