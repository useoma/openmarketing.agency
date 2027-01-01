// Every Node of a session on Windows loads this at its start, through NODE_OPTIONS. Where Windows closes NUL to containers, Node
// can't start a program with stdio 'ignore'. So that one gets the session's own (nothing.py).
'use strict';
const fs = require('fs'), programs = require('child_process');
const NOTHING = '\\\\.\\pipe\\LOCAL\\oma-nothing';

const closed = () => {
  try { fs.closeSync(fs.openSync('\\\\.\\NUL', 'r+')); } catch (error) { return error.code === 'EPERM' || error.code === 'EACCES'; }
  return false;
};

/** Calls `work` with files in the place of 'ignore', which are only needed until the program has started. */
function withFiles(stdio, work) {
  const files = [], parts = typeof stdio === 'string' ? [stdio, stdio, stdio] : stdio;
  if (!Array.isArray(parts) || !parts.includes('ignore')) return work(stdio);
  try {
    return work(parts.map(part => {
      if (part !== 'ignore') return part;
      files.push(fs.openSync(NOTHING, 'r+'));
      return files.at(-1);
    }));
  } finally { for (const file of files) fs.closeSync(file); }
}

if (closed()) {
  const { ChildProcess } = programs, spawn = ChildProcess.prototype.spawn;
  ChildProcess.prototype.spawn = function (options) {
    return withFiles(options?.stdio, stdio => spawn.call(this, { ...options, stdio }));
  };
  for (const name of ['spawnSync', 'execFileSync', 'execSync']) {
    const work = programs[name];
    programs[name] = function (...words) {
      const at = words.findIndex(word => word && typeof word === 'object' && !Array.isArray(word));
      return at < 0 ? work.apply(this, words) : withFiles(words[at].stdio, stdio => work.apply(this, words.with(at, { ...words[at], ...(stdio !== undefined && { stdio }) })));
    };
  }
  require('module').syncBuiltinESMExports();
}
