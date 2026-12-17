import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import * as Blockly from 'blockly/core';
import 'blockly/blocks';
import * as en from 'blockly/msg/en';
Blockly.setLocale(en);
import { pythonGenerator } from 'blockly/python';
import '../src/blocks/arduinoBlocks.js';
import '../src/generators/arduinoGenerators.js';
import { splitShim } from '../src/generators/arduinoGenerators.js';

export const num = (n) => ({ block: { type: 'math_number', fields: { NUM: n } } });

// Rangkai blok-blok menjadi rantai (blok berikutnya = next).
export function chain(...blocks) {
  let head = null;
  for (let i = blocks.length - 1; i >= 0; i--) {
    head = head ? { ...blocks[i], next: { block: head } } : { ...blocks[i] };
  }
  return head;
}

// Muat susunan blok (format sama dengan yang disimpan di database), hasilkan kode Python.
export function generate(blocks, variables = []) {
  const ws = new Blockly.Workspace();
  const state = { blocks: { languageVersion: 0, blocks: Array.isArray(blocks) ? blocks : [blocks] } };
  if (variables.length) state.variables = variables.map((name, i) => ({ name, id: 'v' + (i + 1) }));
  Blockly.serialization.workspaces.load(state, ws);
  const full = pythonGenerator.workspaceToCode(ws);
  ws.dispose();
  return { full, program: splitShim(full).program };
}

export function loadSkulpt() {
  if (globalThis.Sk) return;
  const dir = path.resolve(__dirname, '../public/skulpt');
  vm.runInThisContext(fs.readFileSync(path.join(dir, 'skulpt.min.js'), 'utf8'));
  vm.runInThisContext(fs.readFileSync(path.join(dir, 'skulpt-stdlib.js'), 'utf8'));
}

// Periksa sintaks Python (compile) untuk daftar kode sekaligus.
export function pythonSyntaxErrors(items) {
  const script = [
    'import sys, json',
    'bad = []',
    'for it in json.load(sys.stdin):',
    '    try: compile(it["code"], it["id"], "exec")',
    '    except SyntaxError as e: bad.append([it["id"], str(e)])',
    'print(json.dumps(bad))',
  ].join('\n');
  for (const exe of ['python3', 'python', 'py']) {
    const r = spawnSync(exe, ['-c', script], { input: JSON.stringify(items), encoding: 'utf8' });
    if (r.status === 0) return JSON.parse(r.stdout.trim());
  }
  return null; // Python tidak ditemukan
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
