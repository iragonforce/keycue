'use strict';

// Optional Electron MAIN-process integration. This module reads only the
// registered Menu object and never hooks input or invokes any menu action.
// It must be imported by an application that chooses to export its shortcuts.
const fs = require('node:fs');
const path = require('node:path');
const { randomBytes } = require('node:crypto');

const MODS = new Map([
  ['cmdorctrl', 'CTRL'], ['commandorcontrol', 'CTRL'],
  ['ctrl', 'CTRL'], ['control', 'CTRL'],
  ['cmd', 'SUPER'], ['command', 'SUPER'], ['meta', 'SUPER'],
  ['super', 'SUPER'], ['shift', 'SHIFT'], ['alt', 'ALT'],
  ['option', 'ALT'],
]);
const ORDER = ['SUPER', 'SHIFT', 'CTRL', 'ALT'];
const KEY = new Map([
  ['return', 'ENTER'], ['enter', 'ENTER'], ['esc', 'ESC'],
  ['escape', 'ESC'], ['space', 'SPACE'], ['tab', 'TAB'],
  ['backspace', 'BACKSPACE'], ['delete', 'DELETE'],
  ['pageup', 'PGUP'], ['pagedown', 'PGDN'],
  ['left', 'LEFT'], ['right', 'RIGHT'], ['up', 'UP'], ['down', 'DOWN'],
  ['plus', 'PLUS'], ['minus', 'MINUS'],
]);

function normalizeAccelerator(value, platform = process.platform) {
  if (typeof value !== 'string' || !value || value.length > 128) return null;
  const parts = value.split('+').map(p => p.trim());
  if (!parts.length || parts.some(p => !p)) return null;
  const raw = parts.pop().toLowerCase();
  const key = KEY.get(raw) || raw.toUpperCase();
  if (!/^[A-Z0-9_./,;=\[\]\-\`']{1,40}$/.test(key)) return null;
  const mods = new Set();
  for (let mod of parts) {
    mod = mod.toLowerCase().replace(/\s/g, '');
    if (mod === 'cmdorctrl' || mod === 'commandorcontrol') {
      mods.add(platform === 'darwin' ? 'SUPER' : 'CTRL');
      continue;
    }
    const mapped = MODS.get(mod);
    if (!mapped || mods.has(mapped)) return null;
    mods.add(mapped);
  }
  return ORDER.filter(x => mods.has(x)).concat(key).join('+');
}

function actionName(item, options) {
  // Default uses stable developer-provided IDs and Electron roles, rather
  // than potentially private dynamic menu labels (recent files, chat titles).
  const raw = (typeof options.actionName === 'function'
      ? options.actionName(item)
      : (item.id || item.role ||
         (options.useMenuLabels === true ? item.label : null)));
  if (typeof raw !== 'string') return null;
  const value = raw.trim();
  if (!value || value.length > 120 || /[\\/\r\n\t\0@]/.test(value)) return null;
  if (/https?:|file:|~|\.\./i.test(value)) return null;
  return value;
}

function menuShortcuts(menu, options = {}) {
  const found = [];
  const seen = new Set();
  function visit(menuNode, depth) {
    if (!menuNode || !Array.isArray(menuNode.items) ||
        depth > 10 || found.length >= 250) return;
    for (const item of menuNode.items.slice(0, 500)) {
      if (!item || typeof item !== 'object') continue;
      // Disabled or hidden menu actions are not currently actionable.
      if (item.enabled !== false && item.visible !== false &&
          item.accelerator && item.registerAccelerator !== false) {
        const shortcut = normalizeAccelerator(
          item.accelerator, options.platform || process.platform,
        );
        const action = actionName(item, options);
        if (shortcut && action) {
          const identity = shortcut + '\0' + action;
          if (!seen.has(identity)) {
            found.push({ shortcut, action, category: 'Menu' });
            seen.add(identity);
          }
        }
      }
      visit(item.submenu, depth + 1);
      if (found.length >= 250) break;
    }
  }
  visit(menu, 0);
  return found;
}

function startTicks(pid) {
  const raw = fs.readFileSync('/proc/' + pid + '/stat', 'utf8');
  const end = raw.lastIndexOf(')');
  if (end < 0) throw new Error('Invalid /proc stat');
  const tokens = raw.slice(end + 2).trim().split(/\s+/);
  const value = Number(tokens[19]);
  if (!Number.isSafeInteger(value) || value <= 0) throw new Error('Invalid start ticks');
  return value;
}

function privateDirectory(runtimeDir) {
  if (!runtimeDir || !path.isAbsolute(runtimeDir)) {
    throw new Error('XDG_RUNTIME_DIR must be absolute');
  }
  const directory = path.join(runtimeDir, 'keycue', 'exports');
  fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
  const stat = fs.lstatSync(directory);
  if (!stat.isDirectory() || stat.isSymbolicLink() ||
      stat.uid !== process.getuid() || (stat.mode & 0o077) !== 0) {
    throw new Error('Shortcut exports directory is not private');
  }
  return directory;
}

function publishElectronShortcuts(options) {
  if (!options || !options.electron) throw new Error('Electron main API required');
  if (typeof options.windowClass !== 'string' ||
      !/^[A-Za-z0-9_.-]{1,80}$/.test(options.windowClass)) {
    throw new Error('Explicit Hyprland windowClass is required');
  }
  const runtimeDir = options.runtimeDir || process.env.XDG_RUNTIME_DIR;
  const directory = privateDirectory(runtimeDir);
  const electron = options.electron;
  const menu = Object.prototype.hasOwnProperty.call(options, 'menu')
    ? options.menu
    : electron.Menu.getApplicationMenu();
  const shortcuts = menuShortcuts(menu, options);
  const payload = {
    schema: 1,
    pid: process.pid,
    process_start_ticks: startTicks(process.pid),
    window_class: options.windowClass,
    shortcuts,
  };
  const contents = JSON.stringify(payload);
  if (Buffer.byteLength(contents, 'utf8') > 128_000) {
    throw new Error('Export exceeds reader size bound');
  }
  const tmp = path.join(directory, '.' + process.pid + '.' +
                        randomBytes(8).toString('hex') + '.tmp');
  const dest = path.join(directory, String(process.pid) + '.json');
  let fd = null;
  try {
    fd = fs.openSync(tmp, 'wx', 0o600);
    fs.writeFileSync(fd, contents, { encoding: 'utf8' });
    fs.fsyncSync(fd);
    fs.closeSync(fd);
    fd = null;
    fs.renameSync(tmp, dest);
  } finally {
    if (fd !== null) fs.closeSync(fd);
    try { fs.unlinkSync(tmp); } catch (e) { if (e.code !== 'ENOENT') throw e; }
  }
  return shortcuts.length;
}

function startElectronExporter(options) {
  const intervalMs = options.intervalMs === undefined ? 3000 : options.intervalMs;
  if (!Number.isInteger(intervalMs) || intervalMs < 1000) {
    throw new Error('Polling interval must be at least 1000 ms');
  }
  // Poll because Electron does not emit a generic application-menu-change
  // event; writes occur only if the serialized registry changes.
  let last = '';
  const check = () => {
    const menu = options.electron.Menu.getApplicationMenu();
    const current = JSON.stringify(menuShortcuts(menu, options));
    if (current !== last) {
      publishElectronShortcuts({ ...options, menu });
      last = current;
    }
  };
  check();
  const timer = setInterval(check, intervalMs);
  timer.unref?.();
  return () => clearInterval(timer);
}

module.exports = {
  normalizeAccelerator,
  menuShortcuts,
  publishElectronShortcuts,
  startElectronExporter,
};
