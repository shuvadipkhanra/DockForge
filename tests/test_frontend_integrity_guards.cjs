const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const scripts = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)].map(m => m[1]).join('\n');
const markupOnly = html
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
  .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '');

const BROWSER_BUILTINS = new Set([
  'AbortController', 'Blob', 'DOMParser', 'EventSource', 'FileReader',
  'IntersectionObserver', 'MutationObserver', 'ResizeObserver',
  'TextDecoder', 'TextEncoder', 'URL', 'XMLSerializer',
  'fetch', 'requestAnimationFrame', 'structuredClone',
]);

test('No silent dead typeof fn === "function" guards in frontend/index.html', () => {
  const guarded = [...new Set([...scripts.matchAll(/typeof\s+([A-Za-z_$][\w$]*)\s*===\s*['"]function['"]/g)].map(m => m[1]))];
  const dead = guarded.filter(fn => {
    if (BROWSER_BUILTINS.has(fn)) return false;
    const esc = fn.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const defRe = new RegExp(`(?:\\bfunction\\s+${esc}(?![A-Za-z0-9_$])|\\b(?:const|let|var)\\s+${esc}\\s*=|\\bwindow\\.${esc}\\s*=)`);
    return !defRe.test(scripts);
  });
  assert.deepEqual(dead, [], `Undefined guarded function(s): ${dead.join(', ')}`);
});

test('No duplicate static HTML IDs and all $("id") lookups resolve', () => {
  const staticIds = [...markupOnly.matchAll(/\bid=["']([^"']+)["']/g)].map(m => m[1]);
  const counts = new Map();
  for (const id of staticIds) counts.set(id, (counts.get(id) || 0) + 1);
  const dups = [...counts.entries()].filter(([, n]) => n > 1).map(([id]) => id);
  assert.deepEqual(dups, [], `Duplicate static HTML IDs: ${dups.join(', ')}`);

  const allIds = new Set(staticIds);
  for (const m of scripts.matchAll(/\bid=["']([^"']+)["']/g)) allIds.add(m[1]);
  for (const m of scripts.matchAll(/\.id\s*=\s*["']([^"']+)["']/g)) allIds.add(m[1]);

  const usedIds = [...new Set([...scripts.matchAll(/\$\(\s*['"]([A-Za-z0-9_-]+)['"]\s*\)/g)].map(m => m[1]))];
  const missing = usedIds.filter(id => !allIds.has(id));
  assert.deepEqual(missing, [], `Missing $("id") targets: ${missing.join(', ')}`);
});
