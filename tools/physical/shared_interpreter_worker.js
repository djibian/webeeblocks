#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const {StringDecoder} = require('string_decoder');
const Interpreter = require(path.resolve(
  __dirname,
  '../../plugins/robot_windows/blockly/webeeblocks/interpreter.js'
));

const product = path.resolve(__dirname, '../../plugins/robot_windows/blockly/webeeblocks');
const Contract = require(path.join(product, 'activity_contract.js'));

function extensionProfile(profileId) {
  // Resolve only the canonical A4-A8 identities, not supplied bounds or a
  // second profile catalogue. The exact activities.js dependency is #1348.
  const Activities = require(path.join(product, 'activities.js'));
  const Progression = require(path.join(product, 'grand_prix_progression.js'));
  const reference = Activities.grandPrixRouteProfile(Activities.BLOCK_CATALOG);
  if (profileId === reference.id) return reference;
  for (let activity = 4; activity <= 7; activity++) {
    const profile = Progression.profileFor(activity, reference);
    if (profile.id === profileId) return profile;
  }
  throw new Error('computed horizontal movement, procedures or conditional loops require canonical A4-A8 profile');
}

const MAX_PROTOCOL_BYTES = 1024 * 1024;
const decoder = new StringDecoder('utf8');
let inputBuffer = '';

function readLineSync() {
  while (true) {
    const newline = inputBuffer.indexOf('\n');
    if (newline >= 0) {
      const line = inputBuffer.slice(0, newline);
      inputBuffer = inputBuffer.slice(newline + 1);
      return line;
    }
    const bytes = Buffer.alloc(4096);
    const count = fs.readSync(0, bytes, 0, bytes.length, null);
    if (count === 0) {
      inputBuffer += decoder.end();
      if (inputBuffer.length) {
        const line = inputBuffer;
        inputBuffer = '';
        return line;
      }
      throw new Error('shared interpreter input closed');
    }
    inputBuffer += decoder.write(bytes.subarray(0, count));
    if (Buffer.byteLength(inputBuffer, 'utf8') > MAX_PROTOCOL_BYTES)
      throw new Error('shared interpreter message too large');
  }
}

function send(message) {
  const encoded = JSON.stringify(message);
  if (Buffer.byteLength(encoded, 'utf8') > MAX_PROTOCOL_BYTES)
    throw new Error('shared interpreter message too large');
  process.stdout.write(encoded + '\n');
}

function exactKeys(value, expected) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const keys = Object.keys(value).sort();
  const wanted = expected.slice().sort();
  return keys.length === wanted.length && keys.every((key, index) => key === wanted[index]);
}

let nextCallId = 1;
let site = null;
async function rpc(method, args) {
  const id = nextCallId++;
  send({type: 'call', id, method, args, site});
  const response = JSON.parse(readLineSync());
  const expected = response && response.ok === true
    ? ['type', 'id', 'ok', 'value']
    : ['type', 'id', 'ok'];
  if (!exactKeys(response, expected))
    throw new Error('malformed shared interpreter backend response');
  if (response.type !== 'return' || response.id !== id || typeof response.ok !== 'boolean')
    throw new Error('mismatched shared interpreter backend response');
  if (!response.ok) throw new Error('physical backend call failed closed');
  return response.value;
}

(async function main() {
  try {
    if (process.argv.length !== 2)
      throw new Error('shared interpreter worker accepts no arguments');
    const startup = JSON.parse(readLineSync());
    if (
      !(exactKeys(startup, ['op', 'astBinding']) ||
        (startup.op === 'prepare-supervised-program' &&
         exactKeys(startup, ['op', 'astBinding', 'profileId']))) ||
      !['run-bound-program', 'validate-bound-program', 'prepare-bound-program', 'prepare-supervised-program'].includes(startup.op)
    )
      throw new Error('malformed shared interpreter startup');
    if (typeof startup.astBinding !== 'string' || !startup.astBinding.trim() || startup.astBinding !== startup.astBinding.trim())
      throw new Error('exact AST binding is unavailable');
    const ast = JSON.parse(startup.astBinding);
    // Private host-selected startup, never an AST or ordinary caller option.
    // The host will only resume this parked process after arming its lifetime.
    const supervised = startup.op === 'prepare-supervised-program';
    if (supervised) Interpreter.validateProgram(ast);
    else Interpreter.validateExecutionBudget(ast);
    const facts = Contract.collectAst(ast);
    const conditionalLoops = facts.statements.has('while');
    const procedures = facts.statements.has('call');
    let motionBounds;
    if (facts.computedHorizontal || procedures || conditionalLoops) {
      if (!supervised || typeof startup.profileId !== 'string')
        throw new Error('computed horizontal movement, procedures or conditional loops require supervised canonical profile');
      const profile = extensionProfile(startup.profileId);
      Contract.preflightAst(profile, ast);
      motionBounds = profile.runtime.astBounds;
    }

    const backend = {
      capabilities: {procedures, conditionalLoops},
      takeoff: (height) => rpc('takeoff', [height]),
      land: () => rpc('land', []),
      move: (direction, distance) => rpc('move', [direction, distance]),
      vertical: (direction, distance) => rpc('vertical', [direction, distance]),
      turn: (angle) => rpc('turn', [angle]),
      wait: (seconds) => rpc('wait', [seconds]),
      setSpeed: (speed) => rpc('setSpeed', [speed]),
      setLight: (color) => rpc('setLight', [color]),
      readRange: (direction) => rpc('readRange', [direction])
    };
    if (startup.op !== 'run-bound-program') {
      Interpreter.validateBackendCapabilities(ast, backend);
      send({type: 'validated', ok: true});
      if (startup.op === 'validate-bound-program') return;
      // Exact validated AST stays in this one-shot child. No command, new
      // AST, backend request, or effect is allowed before host continuation.
      const resume = JSON.parse(readLineSync());
      if (!exactKeys(resume, ['op']) || resume.op !== 'execute-prepared-program')
        throw new Error('malformed prepared interpreter continuation');
    }
    const options = {motionBounds, hooks: {
      beforeStep: (context) => {
        site = {path: context.path, kind: context.node.kind, role: context.role};
      }
    }};
    const result = supervised
      ? await Interpreter.runSupervised(ast, backend, options)
      : await Interpreter.run(ast, backend, options);
    send({type: 'done', ok: true, result});
  } catch (error) {
    try {
      send({type: 'done', ok: false, error: {
        name: String(error.name).slice(0, 80),
        message: String(error.message).slice(0, 400), site
      }});
    } catch (_sendError) {
      // The parent will fail closed if the protocol is no longer writable.
    }
    process.exitCode = 1;
  }
})();
