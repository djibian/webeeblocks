#!/usr/bin/env node
'use strict';
// Real pinned library and original V1 bridge; no mocked Blockly. Native
// harnesses independently deserialize the unchanged XML in the Robot Window.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const root = path.resolve(__dirname, '../..');
const base = path.join(root, 'plugins/robot_windows');
const B = require(path.join(base, 'blockly_v2/vendor/blockly_compressed.js'));
const bridge = fs.readFileSync(path.join(base, 'blockly/google-blockly-31ee4ea/blocks/crazyflie.js'), 'utf8');
const win = {};
new Function('Blockly', 'window', bridge)(B, win);
assert.equal(B.VERSION, '13.2.1');
const mission = (...actions) => [['takeoff'], ...actions, ['land']];
const fixtures = {
  CrazyflieL: ['c5fa378140234f447d05177d2dfde6db8e90a2f6', mission(['forward',1],['turn',90],['forward',1])],
  CrazyflieDirect: ['0d1b77e25cfce19a9d0166bee0d9e506f67ddbcc', mission(['forward',2])],
  CrazyflieDetourOffset: ['f9684ae0baea29d419a20c679226d79d493f06de', mission(['forward',1],['turn',90],['forward',1.1])],
  CrazyflieGateMiss: ['e9e1f75efbbf7128580c1fee0ec42712c5c5ce8b', mission(['forward',.5])],
  CrazyflieShortcut85: ['50ac961844bf688980ea29f8de314d48e68f76f8', mission(['forward',1],['turn',85],['forward',1])],
};
for (const [name, [pin, actions]] of Object.entries(fixtures)) {
  const raw = fs.readFileSync(path.join(root, 'controllers/Blockly_Programs', name + '.xml'));
  assert.equal(crypto.createHash('sha1').update('blob ' + raw.length + '\0').update(raw).digest('hex'), pin);
  const ws = new B.Workspace();
  try {
    let prior;
    for (const [kind,value] of actions) {
      const block = ws.newBlock('webeeblocks_' + kind);
      if (kind === 'forward' || kind === 'turn') {
        const key = kind === 'forward' ? 'DISTANCE' : 'ANGLE';
        block.setFieldValue(value,key);
        assert.equal(Number(block.getFieldValue(key)),value);
      }
      if (prior) prior.nextConnection.connect(block.previousConnection);
      prior = block;
    }
    const expected = ['WEBEEBLOCKS_MISSION_V1', ...actions.map(([kind,value]) =>
      kind.toUpperCase() + ' ' + (kind === 'takeoff' ? 1 : kind === 'land' ? 0 :
        kind === 'turn' ? value * Math.PI / 180 : value).toPrecision(17))].join('\n');
    assert.equal(win.WebeeBlocksCrazyflie.workspaceToMissionMessage(ws), expected);
    const block = ws.getAllBlocks(false).find(b => b.getField('DISTANCE'));
    const field = block.getField('DISTANCE'), original = Number(field.getValue());
    const edited = original >= 1.9 ? original - .1 : original + .1;
    B.Events.disable();
    try {
      field.setValue(edited);
      const event = new B.Events.BlockChange(block,'field','DISTANCE',String(original),String(edited));
      let hits = 0;
      ws.addChangeListener(e => { if (e === event) hits++; });
      ws.fireChangeListener(event);
      assert.equal(hits,1);
      assert.equal(event.isUiEvent,false);
    } finally {
      try { field.setValue(original); } finally { B.Events.enable(); }
    }
    assert.equal(win.WebeeBlocksCrazyflie.workspaceToMissionMessage(ws), expected);
    console.log('PASS Blockly 13.2.1 exact V1 fixture values and restored WWI message:', name);
  } finally { ws.dispose(); }
}
