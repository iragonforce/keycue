'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {
  normalizeAccelerator,
  menuShortcuts,
  publishElectronShortcuts,
  startElectronExporter,
} = require('./keycue-exporter.cjs');

test('Electron accelerator parsing uses Linux Ctrl for CmdOrCtrl', () => {
  assert.equal(normalizeAccelerator('CommandOrControl+N', 'linux'), 'CTRL+N');
  assert.equal(normalizeAccelerator('CmdOrCtrl+Shift+T', 'linux'), 'SHIFT+CTRL+T');
  assert.equal(normalizeAccelerator('CmdOrCtrl+Shift+T', 'darwin'), 'SUPER+SHIFT+T');
  assert.equal(normalizeAccelerator('Super+T', 'linux'), 'SUPER+T');
  assert.equal(normalizeAccelerator('Ctrl++', 'linux'), null);
  assert.equal(normalizeAccelerator('Ctrl+Unknown Key', 'linux'), null);
});

const menu = {
  items: [
    {
      label: 'File',
      submenu: {
        items: [
          { label: 'New chat', id: 'new-chat', accelerator: 'CmdOrCtrl+N' },
          { role: 'copy', accelerator: 'Control+C' },
          { label: 'My private document', accelerator: 'Ctrl+E' },
          { id: 'disabled', enabled: false, accelerator: 'Ctrl+Q' },
          { id: 'ignored', registerAccelerator: false, accelerator: 'Ctrl+P' },
        ],
      },
    },
  ],
};

test('Reads only effective, registered menu accelerators with stable IDs', () => {
  assert.deepEqual(menuShortcuts(menu, { platform: 'linux' }), [
    { shortcut: 'CTRL+N', action: 'new-chat', category: 'Menu' },
    { shortcut: 'CTRL+C', action: 'copy', category: 'Menu' },
  ]);
});

test('Rejects dynamic labels by default and disallows paths even if opted in', () => {
  const raw = { items: [
    { label: 'Your secret chat', accelerator: 'Ctrl+N' },
    { label: '/home/person/private.txt', accelerator: 'Ctrl+P' },
  ] };
  assert.deepEqual(menuShortcuts(raw), []);
  const selected = menuShortcuts(raw, { useMenuLabels: true });
  assert.deepEqual(selected, [
    { shortcut: 'CTRL+N', action: 'Your secret chat', category: 'Menu' },
  ]);
});

test('Writes private PID-scoped records atomically without running actions', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'keycue-electron-test-'));
  try {
    const electron = { Menu: { getApplicationMenu: () => menu } };
    const count = publishElectronShortcuts({
      electron, windowClass: 'Chatgpt', runtimeDir: directory,
    });
    assert.equal(count, 2);
    const target = path.join(directory, 'keycue', 'exports', process.pid + '.json');
    const stat = fs.statSync(target);
    assert.equal(stat.mode & 0o077, 0);
    const payload = JSON.parse(fs.readFileSync(target, 'utf8'));
    assert.equal(payload.schema, 1);
    assert.equal(payload.pid, process.pid);
    assert.ok(payload.process_start_ticks > 0);
    assert.equal(payload.window_class, 'Chatgpt');
    assert.equal(payload.shortcuts.length, 2);
    assert.equal(payload.shortcuts[0].action, 'new-chat');
    assert.deepEqual(fs.readdirSync(path.dirname(target)), [process.pid + '.json']);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('Does not write into a non-private registry directory', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'keycue-electron-perms-'));
  try {
    const exportsDir = path.join(directory, 'keycue', 'exports');
    fs.mkdirSync(exportsDir, { recursive: true });
    fs.chmodSync(exportsDir, 0o755);
    assert.throws(() => publishElectronShortcuts({
      electron: { Menu: { getApplicationMenu: () => menu } },
      windowClass: 'Chatgpt',
      runtimeDir: directory,
    }), /not private/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('Watcher can start and stop without instrumenting app input', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'keycue-electron-watch-'));
  try {
    const stop = startElectronExporter({
      electron: { Menu: { getApplicationMenu: () => menu } },
      windowClass: 'Chatgpt', runtimeDir: directory,
      intervalMs: 1200,
    });
    assert.equal(typeof stop, 'function');
    stop();
    assert.ok(fs.existsSync(
      path.join(directory, 'keycue', 'exports', process.pid + '.json')));
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
