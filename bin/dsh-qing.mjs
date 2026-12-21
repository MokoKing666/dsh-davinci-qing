#!/usr/bin/env node
/**
 * Lightweight Node wrapper forwarding `dsh-qing` / `cli-anything-davinci-resolve`
 * to the Python CLI-Anything harness (`cli_anything.davinci_resolve`).
 */

import { spawnSync } from 'node:child_process';
import { accessSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const HARNESS_DIR = join(ROOT, 'agent-harness');

function pythonCandidateExists(candidate) {
  if (existsSync(candidate)) return true;
  try {
    accessSync(candidate);
    return true;
  } catch {
    return false;
  }
}

function pickPython() {
  const candidates = [
    process.env.QING_PYTHON,
    join(ROOT, '.venv', 'Scripts', 'python.exe'),
    join(ROOT, '.venv', 'bin', 'python'),
    'python',
    'python3',
  ].filter(Boolean);

  for (const candidate of candidates) {
    if (candidate.includes('/') || candidate.includes('\\')) {
      if (pythonCandidateExists(candidate)) return candidate;
    } else {
      const probe = spawnSync(candidate, ['--version'], { stdio: 'ignore' });
      if (probe.status === 0) return candidate;
    }
  }
  return 'python';
}

const py = pickPython();
const existingPyPath = process.env.PYTHONPATH || '';
const pathSep = process.platform === 'win32' ? ';' : ':';
const pythonPath = [ROOT, HARNESS_DIR, existingPyPath].filter(Boolean).join(pathSep);

const child = spawnSync(
  py,
  ['-m', 'cli_anything.davinci_resolve', ...process.argv.slice(2)],
  {
    stdio: 'inherit',
    env: { ...process.env, PYTHONPATH: pythonPath },
  },
);

if (child.error) {
  console.error(`[dsh-qing] failed to launch Python harness (${py}): ${child.error.message}`);
  process.exit(1);
}
process.exit(child.status ?? 0);
