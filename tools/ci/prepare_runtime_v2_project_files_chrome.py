#!/usr/bin/env python3
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[2]
html_path = ROOT / 'plugins/robot_windows/blockly_v2/blockly_v2.html'
fixture = (ROOT / 'tools/ci/fixtures/CrazyflieReactiveV2.xml').read_text(encoding='utf-8')
simple_run = '''<xml xmlns="https://developers.google.com/blockly/xml">
  <block type="webeeblocks_v2_takeoff" id="ci_project_takeoff" x="40" y="40">
    <value name="HEIGHT"><shadow type="math_number"><field name="NUM">0.5</field></shadow></value>
    <next><block type="webeeblocks_v2_land" id="ci_project_land"></block></next>
  </block>
</xml>'''
html = html_path.read_text(encoding='utf-8')

seam_match = re.search(r'  <script src="project_ui\.js(?:\?[^\"]+)?"></script>\n', html)
if not seam_match:
    raise SystemExit('project_ui.js seam not found')
seam = seam_match.group(0)

fake_api = r'''
  <script>
  window.__webeeblocksCiRealFileApi = {
    open: typeof window.showOpenFilePicker === 'function',
    save: typeof window.showSaveFilePicker === 'function',
    secureContext: window.isSecureContext === true
  };
  window.__webeeblocksCiFileStore = {bytes: '', writes: 0, names: [], handle: null,
                                      aborts: 0, failNextWrite: false};
  window.__webeeblocksCiFileStore.handle = {
    name: 'ci-roundtrip.wbb',
    async createWritable() {
      // Model FileSystemWritableFileStream: write stages, close commits, abort
      // discards. Writing directly to bytes would hide partial-save regressions.
      const store = window.__webeeblocksCiFileStore;
      let staged = store.bytes;
      let finished = false;
      return {
        async write(text) {
          if (finished) throw new Error('write on finished stream');
          staged = String(text);
          if (store.failNextWrite) {
            store.failNextWrite = false;
            staged = staged.slice(0, 7);
            throw new Error('simulated failed transactional write');
          }
        },
        async close() {
          if (finished) throw new Error('close on finished stream');
          finished = true;
          store.bytes = staged;
          store.writes += 1;
          store.names.push('ci-roundtrip.wbb');
        },
        async abort() {
          if (finished) throw new Error('abort on finished stream');
          finished = true;
          staged = null;
          store.aborts += 1;
        }
      };
    },
    async getFile() {
      return {name: this.name, text: async () => window.__webeeblocksCiFileStore.bytes};
    }
  };
  window.__webeeblocksCiPickerOptions = [];
  window.__webeeblocksCiCancelNext = null;
  function validatePickerOptions(options) {
    if (!options || !Array.isArray(options.types) || !options.types.length)
      throw new TypeError('missing picker types');
    options.types.forEach(function(type) {
      Object.values(type.accept || {}).forEach(function(extensions) {
        extensions.forEach(function(extension) {
          if (!/^\.[A-Za-z0-9]+$/.test(extension) || Array.from(extension).length > 16)
            throw new TypeError('invalid picker extension: ' + extension);
        });
      });
    });
  }
  // Only the simulated picker harness issues programmatic clicks.
  const makeTransport = WebeeBlocksProjectFiles.createBrowserTransport;
  WebeeBlocksProjectFiles.createBrowserTransport = function(view, doc) {
    const simulated = Object.assign(new EventTarget(), {
      crypto, performance, BroadcastChannel, setTimeout: setTimeout.bind(view),
      clearTimeout: clearTimeout.bind(view), navigator: {userActivation:{isActive:true}},
      showOpenFilePicker:view.showOpenFilePicker, showSaveFilePicker:view.showSaveFilePicker
    });
    return makeTransport(simulated, Object.assign(new EventTarget(),
      {visibilityState:'visible', hasFocus:()=>true}));
  };
  window.showSaveFilePicker = async function(options) {
    validatePickerOptions(options);
    window.__webeeblocksCiPickerOptions.push({kind:'save', options:options});
    if (window.__webeeblocksCiCancelNext === 'save') {
      window.__webeeblocksCiCancelNext = null;
      throw new DOMException('cancelled', 'AbortError');
    }
    return window.__webeeblocksCiFileStore.handle;
  };
  window.showOpenFilePicker = async function(options) {
    validatePickerOptions(options);
    window.__webeeblocksCiPickerOptions.push({kind:'open', options:options});
    if (window.__webeeblocksCiCancelNext === 'open') {
      window.__webeeblocksCiCancelNext = null;
      throw new DOMException('cancelled', 'AbortError');
    }
    return [window.__webeeblocksCiFileStore.handle];
  };
  </script>
'''

harness = r'''
  <script>
  (function() {
    function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
    let seq = 0;
    let reportChain = Promise.resolve();
    let debugPauseCount = 0;
    function report(event, detail) {
      const payload = {seq: seq++, event, detail: detail === undefined ? null : detail, wall_ms: Date.now()};
      reportChain = reportChain.then(() => fetch('http://127.0.0.1:8765/event', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
      }));
      return reportChain;
    }
    async function waitFor(predicate, label, timeoutMs) {
      const start = Date.now();
      while (Date.now() - start < timeoutMs) {
        if (predicate()) return;
        await sleep(25);
      }
      throw new Error('timeout waiting for ' + label);
    }
    function currentAst() { return WebeeBlocksSemanticAst.compileWorkspace(workspace); }
    function same(left, right) { return JSON.stringify(left) === JSON.stringify(right); }
    function click(id) { document.getElementById(id).click(); }
    function firstMove() { return workspace.getBlocksByType('webeeblocks_v2_move', false)[0]; }
    function loadXml(xml) {
      workspace.clear();
      Blockly.Xml.domToWorkspace(Blockly.utils.xml.textToDom(xml), workspace);
    }
    async function expectOpenError(bytes, expectedAst, writes, label) {
      window.__webeeblocksCiFileStore.bytes = bytes;
      click('projectOpen');
      await waitFor(() => document.getElementById('projectFileState').dataset.error === 'true', label + ' error', 3000);
      if (!same(currentAst(), expectedAst)) throw new Error(label + ' replaced current valid AST');
      if (window.__webeeblocksCiFileStore.writes !== writes) throw new Error(label + ' caused write');
      document.getElementById('projectFileState').dataset.error = 'false';
    }

    window.addEventListener('error', e => report('WINDOW_ERROR', {message:e.message, filename:e.filename, lineno:e.lineno}));
    window.addEventListener('unhandledrejection', e => report('UNHANDLED_REJECTION', String(e.reason)));
    window.addEventListener('webeeblocks-debug-paused', () => { debugPauseCount += 1; });

    window.addEventListener('load', async function() {
      try {
        // Runtime READY has a 35 s transport budget; the CI browser must not
        // time out before that same product handshake can finish on software GL.
        await waitFor(() => window.workspace && window.WebeeBlocksProjectManager, 'project manager', 35000);
        await report('FILE_API_BOUNDARY', window.__webeeblocksCiRealFileApi);
        if (String(Blockly.VERSION) !== '13.2.1') throw new Error('unexpected Blockly version ' + Blockly.VERSION);
        if (!document.getElementById('projectOpen') || !document.getElementById('projectSave') || !document.getElementById('projectSaveAs'))
          throw new Error('manual project buttons missing');
        if (document.body.dataset.projectFileMode !== 'browser-native') throw new Error('R2025a Chrome project file mode is not browser-native');

        loadXml(__FIXTURE__);
        const initialAst = currentAst();
        await report('INITIAL_AST', initialAst);

        if (document.getElementById('projectOpen').disabled ||
            document.getElementById('projectSaveAs').disabled ||
            !document.getElementById('projectSave').disabled)
          throw new Error('initial project button state is not Open/SaveAs enabled and Save disabled');
        click('projectSaveAs');
        await waitFor(() => window.__webeeblocksCiFileStore.writes === 1, 'Save As write', 3000);
        if (document.getElementById('projectSave').disabled)
          throw new Error('Save did not enable after successful Save As');
        const writesBeforeCancel = window.__webeeblocksCiFileStore.writes;
        const stateBeforeCancel = document.getElementById('projectFileState').textContent;
        window.__webeeblocksCiCancelNext = 'save';
        click('projectSaveAs');
        await waitFor(() => window.__webeeblocksCiCancelNext === null && !runtimeProjectPending,
          'save cancellation settled', 3000);
        if (window.__webeeblocksCiFileStore.writes !== writesBeforeCancel ||
            document.getElementById('projectFileState').textContent !== stateBeforeCancel ||
            document.getElementById('projectSave').disabled)
          throw new Error('Save As cancellation changed writes/state/target');
        window.__webeeblocksCiCancelNext = 'open';
        click('projectOpen');
        await waitFor(() => window.__webeeblocksCiCancelNext === null && !runtimeProjectPending,
          'open cancellation settled', 3000);
        if (window.__webeeblocksCiFileStore.writes !== writesBeforeCancel ||
            document.getElementById('projectFileState').textContent !== stateBeforeCancel ||
            document.getElementById('projectSave').disabled)
          throw new Error('Open cancellation changed writes/state/target');
        await report('CANCELLATION_STATE_OK', {writes:writesBeforeCancel});
        const savedBytes = window.__webeeblocksCiFileStore.bytes;
        const savedObject = JSON.parse(savedBytes);
        if (JSON.stringify(Object.keys(savedObject).sort()) !== JSON.stringify(['activity','format','version','workspace']))
          throw new Error('unexpected project root fields');
        if (savedObject.format !== 'webeeblocks-project' || savedObject.version !== 1)
          throw new Error('unexpected project format/version');
        if (savedObject.activity.id !== 'reactive-obstacle-v2' || savedObject.activity.semantics !== 'webeeblocks-ast-v1')
          throw new Error('unexpected activity compatibility fields');
        for (const forbidden of ['identity','attempt','result','score','debug','progress','history']) {
          if (savedBytes.toLowerCase().includes('"' + forbidden)) throw new Error('forbidden stored field ' + forbidden);
        }
        await report('SAVE_AS_OK', {bytes:savedBytes.length, writes:1});

        // Fail one explicit Save after staging truncated data. Chrome must
        // preserve the previously committed .wbb and retain the Save target.
        window.__webeeblocksCiFileStore.failNextWrite = true;
        firstMove().getInputTargetBlock('DISTANCE').setFieldValue('0.9', 'NUM');
        click('projectSave');
        await waitFor(() => document.getElementById('projectFileState').dataset.error === 'true',
          'failed Save error', 3000);
        if (window.__webeeblocksCiFileStore.bytes !== savedBytes ||
            window.__webeeblocksCiFileStore.writes !== 1 ||
            window.__webeeblocksCiFileStore.aborts !== 1 ||
            document.getElementById('projectSave').disabled)
          throw new Error('failed Save committed partial bytes, skipped abort or lost target');
        document.getElementById('projectFileState').dataset.error = 'false';
        await report('SAVE_WRITE_ABORT_OK', {writes:1, aborts:1, bytes:savedBytes.length});

        firstMove().getInputTargetBlock('DISTANCE').setFieldValue('0.8', 'NUM');
        await sleep(150);
        if (window.__webeeblocksCiFileStore.writes !== 1) throw new Error('workspace edit triggered persistence write');
        await report('EDIT_NO_WRITE_OK', {writes:window.__webeeblocksCiFileStore.writes});

        window.__webeeblocksCiFileStore.bytes = savedBytes;
        click('projectOpen');
        await waitFor(() => same(currentAst(), initialAst), 'Open AST restoration', 3000);
        if (window.__webeeblocksCiFileStore.writes !== 1) throw new Error('Open triggered persistence write');
        await report('OPEN_ROUNDTRIP_OK', currentAst());

        firstMove().getInputTargetBlock('DISTANCE').setFieldValue('0.7', 'NUM');
        const editedAst = currentAst();
        click('projectSave');
        await waitFor(() => window.__webeeblocksCiFileStore.writes === 2, 'explicit Save write', 3000);
        const editedBytes = window.__webeeblocksCiFileStore.bytes;
        firstMove().getInputTargetBlock('DISTANCE').setFieldValue('0.4', 'NUM');
        window.__webeeblocksCiFileStore.bytes = editedBytes;
        click('projectOpen');
        await waitFor(() => same(currentAst(), editedAst), 'edited Save AST restoration', 3000);
        const pickerCalls = window.__webeeblocksCiPickerOptions;
        const savePicker = pickerCalls.find(entry => entry.kind === 'save').options;
        const openPicker = pickerCalls.find(entry => entry.kind === 'open').options;
        if (savePicker.suggestedName.slice(-4) !== '.wbb' ||
            JSON.stringify(savePicker.types[0].accept['application/json']) !== JSON.stringify(['.wbb']) ||
            JSON.stringify(openPicker.types[0].accept['application/json']) !== JSON.stringify(['.wbb','.json']))
          throw new Error('product picker options are not the exact 71-D1 contract');
        await report('PICKER_OPTIONS_OK', {
          save:savePicker.types[0].accept['application/json'],
          open:openPicker.types[0].accept['application/json'],
          suggestedName:savePicker.suggestedName
        });
        await report('SAVE_UPDATE_OK', {writes:window.__webeeblocksCiFileStore.writes, ast:currentAst()});

        const stableAst = currentAst();
        const stableWrites = window.__webeeblocksCiFileStore.writes;
        await expectOpenError('{bad json', stableAst, stableWrites, 'malformed');
        const unsupported = JSON.parse(editedBytes); unsupported.version = 999;
        await expectOpenError(JSON.stringify(unsupported), stableAst, stableWrites, 'version');
        const incompatible = JSON.parse(editedBytes); incompatible.activity.id = 'unknown-profile';
        await expectOpenError(JSON.stringify(incompatible), stableAst, stableWrites, 'activity');
        const forbidden = JSON.parse(editedBytes); forbidden.history = [{score:1}];
        await expectOpenError(JSON.stringify(forbidden), stableAst, stableWrites, 'history');
        await report('FAIL_CLOSED_OK', {writes:window.__webeeblocksCiFileStore.writes, ast:currentAst()});

        // Exercise the real Runtime v2 run path and the real #67 step controls.
        loadXml(__SIMPLE_RUN__);
        await waitFor(() => window.runtimeBackend && window.runtimeBackend.ready === true,
          'Runtime v2 ready before debug run', 15000);
        const writesBeforeRun = window.__webeeblocksCiFileStore.writes;
        document.getElementById('stepMode').checked = true;
        const runPromise = window.runProgram();
        await waitFor(() => debugPauseCount >= 1 && document.getElementById('stepNext').disabled === false,
          'first real debug pause', 5000);
        if (window.__webeeblocksCiFileStore.writes !== writesBeforeRun)
          throw new Error('starting real debug run triggered persistence write');
        click('stepNext');
        await waitFor(() => debugPauseCount >= 2 && document.getElementById('stepNext').disabled === false,
          'second real debug pause', 20000);
        if (window.__webeeblocksCiFileStore.writes !== writesBeforeRun)
          throw new Error('real Pas suivant triggered persistence write');
        click('stepContinue');
        await runPromise;
        if (document.getElementById('runtimeState').textContent !== 'TERMINÉ')
          throw new Error('real debug run did not complete');
        if (window.__webeeblocksCiFileStore.writes !== writesBeforeRun)
          throw new Error('real run/debug completion triggered persistence write');
        document.getElementById('stepMode').checked = false;
        await report('RUN_DEBUG_NO_WRITE_OK', {writes:window.__webeeblocksCiFileStore.writes, pauses:debugPauseCount});
        await report('PROJECT_FILES_TEST_COMPLETE', {ast:currentAst(), fileApi:window.__webeeblocksCiRealFileApi});
      } catch (error) {
        await report('ERROR', error && error.stack ? error.stack : String(error));
      }
    });
  })();
  </script>
'''.replace('__FIXTURE__', json.dumps(fixture)).replace('__SIMPLE_RUN__', json.dumps(simple_run))

html = html.replace(seam, fake_api + seam + harness, 1)
html_path.write_text(html, encoding='utf-8')
