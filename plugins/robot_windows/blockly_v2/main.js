var runtimeProfile = null;
var profileFieldOptions = null;
var workspace = null;
var robotWindow = null;
var runtimeBackend = null;
var runtimeRunning = false;
var runtimeTerminal = false;
// The interpreter can finish before the live-world evaluator settles.
var runtimeOutcomePending = false;
var runtimeResetPending = false;
var runtimeStopPending = false;
var runtimeStopRequested = false;
var runtimeStopCompletion = null;
// Unknown STOP outcome forbids new native effects until the session restarts.
var runtimeSafetyUnknown = false;
var runtimeScenePending = false;
var runtimeProjectPending = false;
var runtimeDebug = null;
var runtimeExecutionSettled = null;
var debugCurrentBlockId = null;
var debugFollowExecution = true;
var WEBEEBLOCKS_MAIN_SCRIPT_URL = document.currentScript && document.currentScript.src;

var WEBEEBLOCKS_WORKSPACE_SCALE = 0.90;
var WEBEEBLOCKS_CREATE_VARIABLE_CALLBACK = 'WEBEEBLOCKS_CREATE_VARIABLE';

var WebeeBlocksStudentTheme = Blockly.Theme.defineTheme('webeeblocksStudent', {
  base: Blockly.Themes.Classic,
  blockStyles: {
    flight_blocks: { colourPrimary: '#2563EB', colourSecondary: '#1D4ED8', colourTertiary: '#1E40AF' },
    control_blocks: { colourPrimary: '#7C3AED', colourSecondary: '#6D28D9', colourTertiary: '#5B21B6' },
    sensor_blocks: { colourPrimary: '#0E7490', colourSecondary: '#0F5F73', colourTertiary: '#164E63' },
    operator_blocks: { colourPrimary: '#047857', colourSecondary: '#046C4E', colourTertiary: '#065F46' },
    variable_blocks: { colourPrimary: '#B45309', colourSecondary: '#92400E', colourTertiary: '#78350F' },
    logic_blocks: { colourPrimary: '#7C3AED', colourSecondary: '#6D28D9', colourTertiary: '#5B21B6' },
    loop_blocks: { colourPrimary: '#7C3AED', colourSecondary: '#6D28D9', colourTertiary: '#5B21B6' },
    math_blocks: { colourPrimary: '#047857', colourSecondary: '#046C4E', colourTertiary: '#065F46' },
    procedure_blocks: { colourPrimary: '#A21CAF', colourSecondary: '#86198F', colourTertiary: '#701A75' }
  },
  categoryStyles: {
    flight_category: {colour: '#2563EB'},
    control_category: {colour: '#7C3AED'},
    sensor_category: {colour: '#0E7490'},
    operator_category: {colour: '#047857'},
    variable_category: {colour: '#B45309'},
    procedure_category: {colour: '#A21CAF'}
  },
  componentStyles: {
    workspaceBackgroundColour: '#f7f9fc', toolboxBackgroundColour: '#ffffff', toolboxForegroundColour: '#263342',
    flyoutBackgroundColour: '#eef2f7', flyoutForegroundColour: '#263342', flyoutOpacity: 1,
    scrollbarColour: '#64778c', scrollbarOpacity: 0.95, insertionMarkerColour: '#167f91', insertionMarkerOpacity: 0.35,
    cursorColour: '#167f91', selectedGlowColour: '#167f91', selectedGlowOpacity: 0.18,
    replacementGlowColour: '#167f91', replacementGlowOpacity: 0.18
  },
  fontStyle: { family: 'Inter, Aptos, Segoe UI, Arial, sans-serif', weight: '600', size: 12 },
  startHats: false
});

// The control and its callback must consult the same admission rule.
// Stop ownership lasts until the attempt settles, not just until its ACK.
function canRunProgram() {
  var classroom=window.WebeeBlocksClassroomContexts;
  if(classroom && !classroom.editorReady)return false;
  return !!(runtimeBackend && runtimeBackend.ready) &&
    !runtimeSafetyUnknown && !runtimeRunning && !runtimeTerminal && !runtimeOutcomePending &&
    !runtimeResetPending && !runtimeStopPending && !runtimeScenePending && !runtimeProjectPending;
}

function supportsSimulationStop() {
  return !!(runtimeBackend && runtimeBackend.capabilities &&
    runtimeBackend.capabilities.simulationStop === true);
}

function canStopSimulation() {
  return runtimeRunning && !!(runtimeBackend && runtimeBackend.ready) &&
    supportsSimulationStop() && !runtimeOutcomePending && !runtimeStopPending && !runtimeStopRequested;
}

function supportsSimulationReset() {
  return !!(runtimeBackend && runtimeBackend.capabilities &&
    runtimeBackend.capabilities.simulationReset === true);
}

function resetPrerequisitesMet() {
  return !!(runtimeBackend && runtimeBackend.ready) &&
    !runtimeSafetyUnknown && !runtimeOutcomePending && !runtimeResetPending &&
    !runtimeStopPending && !runtimeScenePending;
}

function canStopForManualReset() {
  return !!(runtimeDebug && runtimeDebug.waiter) && canStopSimulation();
}

function canManuallyResetSimulation() {
  return resetPrerequisitesMet() && supportsSimulationReset() && !runtimeProjectPending &&
    (runtimeRunning ? canStopForManualReset() : runtimeTerminal);
}

function updateRuntimeActions() {
  var submit = document.getElementById('submit');
  var reset = document.getElementById('resetSimulation');
  var stop = document.getElementById('stopSimulation');
  var primaryIsStop = runtimeRunning === true || runtimeOutcomePending === true;
  var primaryLabel = primaryIsStop ? 'Arrêter le vol' : 'Lancer le vol';
  submit.textContent = primaryLabel;
  if (typeof submit.setAttribute === 'function') submit.setAttribute('aria-label', primaryLabel);
  submit.disabled = primaryIsStop ? !canStopSimulation() : !canRunProgram();
  if (stop) {
    stop.hidden = true;
    stop.disabled = true;
  }
  if (reset) {
    reset.hidden = !supportsSimulationReset();
    var pausedDebugStop = canStopForManualReset();
    reset.disabled = !canManuallyResetSimulation();
    reset.textContent = pausedDebugStop ? 'Arrêter puis réinitialiser' : 'Réinitialiser';
  }
}

function setRuntimeStatus(state, detail) {
  if (robotWindow && robotWindow.transportClosed) {
    runtimeSafetyUnknown = true;
    runtimeTerminal = true;
    state = 'ERREUR';
    detail = robotWindow.transportFailureCode === 'DOCUMENT_IN_USE' ?
      'Cette simulation est déjà utilisée par un autre document. Ouvrez une nouvelle simulation.' :
      'Session Webots interrompue. L’arrêt du drone n’est pas confirmé. Prévenez votre enseignant, la réinitialisation est bloquée.';
  }
  document.getElementById('runtimeState').textContent = state;
  document.getElementById('runtimeDetail').textContent = detail || '';
  document.body.dataset.runtimeState = state;
  window.dispatchEvent(new CustomEvent('webeeblocks-runtime-v2', { detail: {state: state, detail: detail || null} }));
  updateRuntimeActions();
}

function setRuntimeFailure(error, missionOutcome) {
  var outcome = WebeeBlocksRuntimeOutcome.classify(error);
  // A lost STOP acknowledgement is an existing safety interlock, not a
  // confirmed stop or a pupil-correctable failure. Do not invite RESET.
  var presentation = runtimeSafetyUnknown ? {
    state: 'ERREUR',
    detail: 'L’arrêt du drone n’est pas confirmé. Ne relancez pas le programme. Prévenez votre enseignant : la réinitialisation est bloquée.'
  } : (missionOutcome || outcome);
  console.error(error);
  window.dispatchEvent(new CustomEvent('webeeblocks-runtime-v2-diagnostic', {
    detail: {
      studentState: presentation.state,
      machineCode: outcome.machineCode,
      technicalMessage: error && error.message ? error.message : String(error)
    }
  }));
  var detail = presentation.detail;
  if (!runtimeSafetyUnknown && missionOutcome && runtimeProfile && runtimeProfile.evaluation &&
      runtimeProfile.evaluation.oracle === 'grand-prix-route-v2' &&
      error && error.code === 'TIME_LIMIT')
    detail += ' | Sécurité : atterrissage imposé';
  setRuntimeStatus(presentation.state, detail);
}

function categoryLabel(category) {
  if (category === 'flight') return 'Vol';
  if (category === 'control') return 'Contrôle';
  if (category === 'sensor') return 'Capteurs';
  if (category === 'operator') return 'Opérateurs';
  if (category === 'variable') return 'Variables';
  if (category === 'procedure') return 'Procédures';
  throw new Error('unknown toolbox category: ' + category);
}
function categoryStyle(category) {
  if (category === 'flight') return 'flight_category';
  if (category === 'control') return 'control_category';
  if (category === 'sensor') return 'sensor_category';
  if (category === 'operator') return 'operator_category';
  if (category === 'variable') return 'variable_category';
  if (category === 'procedure') return 'procedure_category';
  throw new Error('unknown toolbox category: ' + category);
}
function overrideBuiltinBlockStyle(type, style) {
  var definition = Blockly.Blocks[type];
  if (!definition || typeof definition.init !== 'function') throw new Error('cannot style unknown Blockly block: ' + type);
  var originalInit = definition.init;
  definition.init = function() { originalInit.call(this); this.setStyle(style); };
}
function applySemanticBuiltinStyles() {
  overrideBuiltinBlockStyle('logic_compare', 'operator_blocks');
  overrideBuiltinBlockStyle('logic_operation', 'operator_blocks');
  overrideBuiltinBlockStyle('math_number', 'operator_blocks');
  overrideBuiltinBlockStyle('math_arithmetic', 'operator_blocks');
  overrideBuiltinBlockStyle('math_change', 'variable_blocks');
  overrideBuiltinBlockStyle('variables_set', 'variable_blocks');
  overrideBuiltinBlockStyle('variables_get', 'variable_blocks');
}

// Toolbox shadows are explicit editable Blockly numbers, not runtime fallbacks.
function appendNumericShadow(block, socket, number) {
  var value = document.createElement('value');
  value.setAttribute('name', socket);
  var shadow = document.createElement('shadow');
  shadow.setAttribute('type', 'math_number');
  var field = document.createElement('field');
  field.setAttribute('name', 'NUM');
  field.textContent = String(number);
  shadow.appendChild(field);
  value.appendChild(shadow);
  block.appendChild(value);
}

function profileNumberDefault(profile, preferred) {
  var limits = profile.parameterBounds && profile.parameterBounds.math_number &&
    profile.parameterBounds.math_number.NUM || {};
  var min = Number.isFinite(limits.min) ? limits.min : preferred;
  var max = Number.isFinite(limits.max) ? limits.max : preferred;
  return Math.max(min, Math.min(preferred, max));
}

function buildToolbox(profile) {
  var toolbox = document.createElement('xml');
  var groups = {flight: [], control: [], sensor: [], operator: [], variable: [], procedure: []};
  profile.toolbox.forEach(function(type) {
    var definition = WebeeBlocksActivities.BLOCK_CATALOG[type];
    var category = (definition && definition.category) || 'control';
    if (!Object.prototype.hasOwnProperty.call(groups, category)) throw new Error('unsupported toolbox category for ' + type + ': ' + category);
    // A number remains an allowed block in the profile and in saved projects.
    // Numeric expression sockets now already offer one without a separate flyout item.
    if (type !== 'math_number') groups[category].push(type);
  });
  ['flight', 'control', 'sensor', 'operator', 'variable', 'procedure'].forEach(function(category) {
    if (!groups[category].length) return;
    var categoryNode = document.createElement('category');
    categoryNode.setAttribute('name', categoryLabel(category));
    categoryNode.setAttribute('categorystyle', categoryStyle(category));
    if (category === 'procedure') {
      categoryNode.setAttribute('custom', 'WEBEEBLOCKS_PROCEDURES');
      toolbox.appendChild(categoryNode);
      return;
    }
    if (category === 'variable') {
      var createButton = document.createElement('button');
      createButton.setAttribute('text', 'Créer une variable…');
      createButton.setAttribute('callbackKey', WEBEEBLOCKS_CREATE_VARIABLE_CALLBACK);
      categoryNode.appendChild(createButton);
    }
    groups[category].forEach(function(type) {
      var block = document.createElement('block'); block.setAttribute('type', type);
      if (type === 'webeeblocks_v2_takeoff' || type === 'webeeblocks_v2_move' ||
          type === 'webeeblocks_v2_vertical') {
        var bounds = profile.runtime && profile.runtime.astBounds || {};
        var name = type === 'webeeblocks_v2_takeoff' ? 'takeoff.height_m' :
          type === 'webeeblocks_v2_vertical' ? 'vertical.distance_m' : 'move.distance_m';
        var limits = bounds[name] || {};
        var preferred = type === 'webeeblocks_v2_takeoff' ? 0.5 :
          type === 'webeeblocks_v2_vertical' ? 0.2 : 0.3;
        var minimum = Number.isFinite(limits.min) ? limits.min : preferred;
        var maximum = Number.isFinite(limits.max) ? limits.max : preferred;
        appendNumericShadow(block, type === 'webeeblocks_v2_takeoff' ? 'HEIGHT' : 'DISTANCE',
          Math.max(minimum, Math.min(preferred, maximum)));
      }
      var defaults = {
        controls_repeat_ext: [['TIMES', 3]],
        variables_set: [['VALUE', 0]],
        math_change: [['DELTA', 1]],
        logic_compare: [['A', 0], ['B', 1]],
        math_arithmetic: [['A', 1], ['B', 1]]
      }[type] || [];
      defaults.forEach(function(entry) {
        appendNumericShadow(block, entry[0], profileNumberDefault(profile, entry[1]));
      });
      categoryNode.appendChild(block);
    });
    toolbox.appendChild(categoryNode);
  });
  return toolbox;
}

function receiveMessage(value) {
  if (runtimeBackend && runtimeBackend.handleMessage(value)) {
    window.dispatchEvent(new CustomEvent('webeeblocks-wwi', {detail: value}));
    return;
  }
  console.log('Unhandled Robot Window message:', value);
}

function setDebugControls(paused) {
  document.getElementById('stepNext').disabled = !paused;
  document.getElementById('stepContinue').disabled = !paused;
  document.getElementById('debugShowCurrent').disabled = !paused || !debugCurrentBlockId;
  document.getElementById('stepMode').disabled = runtimeRunning || runtimeResetPending;
}

function markManualDebugNavigation() {
  if (runtimeRunning && runtimeDebug && runtimeDebug.enabled) debugFollowExecution = false;
}

// Blockly's native view movement is not a Blockly program change.
function showDebugCurrentBlock(force) {
  if (!workspace || !debugCurrentBlockId || typeof workspace.centerOnBlock !== 'function') return false;
  var block = workspace.getBlockById(debugCurrentBlockId);
  if (!block) return false;
  if (!force && typeof block.getSvgRoot === 'function' && typeof workspace.getParentSvg === 'function') {
    var svg = block.getSvgRoot();
    var background = workspace.getParentSvg().querySelector('.blocklyMainBackground');
    if (svg && background) {
      var bounds = svg.getBoundingClientRect();
      var view = background.getBoundingClientRect();
      var margin = 16;
      if (bounds.width > 0 && bounds.height > 0 &&
          bounds.left >= view.left + margin && bounds.right <= view.right - margin &&
          bounds.top >= view.top + margin && bounds.bottom <= view.bottom - margin)
        return true; // Do not jump when the block is already visible.
    }
  }
  workspace.centerOnBlock(debugCurrentBlockId, true);
  return true;
}
function studentDirectionLabel(direction) {
  var labels = {front: 'devant', back: 'derrière', left: 'à gauche', right: 'à droite', up: 'au-dessus'};
  if (!Object.prototype.hasOwnProperty.call(labels, direction)) throw new Error('unsupported student direction: ' + direction);
  return labels[direction];
}
function renderObservationRows(target, keys, label, value) {
  // Structural rows in browsers; preserve the minimal text-only DOM used by
  // existing runtime/reset contract tests and any non-HTML consumers.
  if (typeof target.replaceChildren !== 'function' || typeof target.appendChild !== 'function') {
    target.textContent = keys.length ? keys.map(function(key) {
      return label(key) + ' = ' + value(key);
    }).join(' · ') : '—';
    return;
  }
  target.replaceChildren();
  if (!keys.length) {
    var empty = document.createElement('div');
    empty.className = 'observationEmpty';
    empty.textContent = '—';
    target.appendChild(empty);
  }
  keys.forEach(function(key) {
    var item = document.createElement('div');
    item.className = 'observationItem';
    var name = document.createElement('dt');
    name.textContent = label(key);
    var reading = document.createElement('dd');
    reading.textContent = value(key);
    item.appendChild(name);
    item.appendChild(reading);
    target.appendChild(item);
  });
}
function renderSensorValues(values) {
  var readings = values || {};
  renderObservationRows(document.getElementById('debugSensors'), Object.keys(readings),
    studentDirectionLabel, function(direction) { return String(readings[direction]) + ' m'; });
}
function renderVariables(values) {
  var row = document.getElementById('debugVariablesRow');
  var readings = values || {};
  var keys = Object.keys(readings);
  row.hidden = keys.length === 0;
  renderObservationRows(document.getElementById('debugVariables'), keys,
    function(name) { return name; }, function(name) { return String(readings[name]); });
}
function wireFloatingPanels() {
  var controls = [
    {button: 'activityInstructionsToggle', panel: 'activityInstructions', close: 'activityInstructionsClose'},
    {button: 'observationToggle', panel: 'observationInspector', close: 'observationClose'}
  ].map(function(spec) {
    return {button: document.getElementById(spec.button),
      panel: document.getElementById(spec.panel), close: document.getElementById(spec.close)};
  });
  var shell = document.getElementById('workspaceShell');
  var layer = 5000;
  function bringForward(control) { if (control.panel.style) control.panel.style.zIndex = String(++layer); }
  function setOpen(control, opened, focus) {
    control.panel.hidden = !opened;
    control.button.setAttribute('aria-expanded', opened ? 'true' : 'false');
    if (opened) { bringForward(control); if (focus) control.close.focus(); }
    else if (focus) control.button.focus();
  }
  controls.forEach(function(control) {
    control.button.addEventListener('click', function() {
      setOpen(control, control.panel.hidden, true);
    });
    control.close.addEventListener('click', function() { setOpen(control, false, true); });
    var header = control.panel.querySelector && control.panel.querySelector('.floatingPanelHeader');
    if (!header || typeof header.addEventListener !== 'function') return;
    var drag = null;
    function finishDrag(event) {
      if (!drag || event.pointerId !== drag.id) return;
      drag = null;
      if (header.hasPointerCapture && header.hasPointerCapture(event.pointerId))
        header.releasePointerCapture(event.pointerId);
    }
    header.addEventListener('pointerdown', function(event) {
      if (control.panel.hidden || event.button !== 0 ||
          (event.target.closest && event.target.closest('button'))) return;
      var parent = shell.getBoundingClientRect();
      var bounds = control.panel.getBoundingClientRect();
      drag = {id: event.pointerId, x: event.clientX, y: event.clientY,
        left: bounds.left - parent.left, top: bounds.top - parent.top};
      bringForward(control);
      if (header.setPointerCapture) {
        try { header.setPointerCapture(event.pointerId); } catch (error) { /* synthetic events have no active pointer */ }
      }
      event.preventDefault();
    });
    header.addEventListener('pointermove', function(event) {
      if (!drag || event.pointerId !== drag.id) return;
      var width = shell.clientWidth, height = shell.clientHeight;
      var left = Math.max(0, Math.min(drag.left + event.clientX - drag.x,
        Math.max(0, width - control.panel.offsetWidth)));
      var top = Math.max(0, Math.min(drag.top + event.clientY - drag.y,
        Math.max(0, height - control.panel.offsetHeight)));
      control.panel.style.left = left + 'px';
      control.panel.style.top = top + 'px';
      control.panel.style.right = 'auto';
      control.panel.style.bottom = 'auto';
    });
    header.addEventListener('pointerup', finishDrag);
    header.addEventListener('pointercancel', finishDrag);
    header.addEventListener('lostpointercapture', finishDrag);
  });
  document.addEventListener('keydown', function(event) {
    if (event.key !== 'Escape') return;
    var active = controls.filter(function(control) { return !control.panel.hidden; })
      .sort(function(a, b) { return Number(b.panel.style && b.panel.style.zIndex || 0) -
        Number(a.panel.style && a.panel.style.zIndex || 0); })[0];
    if (active) { event.preventDefault(); setOpen(active, false, true); }
  });
  // Always show the student measurements without stealing keyboard focus.
  // Instructions may open and close independently of this inspector.
  setOpen(controls[1], true, false);
}
function wireDebugControls() {
  runtimeDebug = WebeeBlocksExecutionObserver.create(workspace, {
    onBegin: function(detail) {
      debugCurrentBlockId = null;
      debugFollowExecution = true;
      document.getElementById('debugState').textContent = detail.enabled ? 'Pas à pas actif' : 'Observation inactive';
      renderSensorValues({}); renderVariables(null); setDebugControls(false);
    },
    onActive: function(detail) {
      debugCurrentBlockId = detail.blockId || null;
      var block = detail.blockId ? workspace.getBlockById(detail.blockId) : null;
      window.dispatchEvent(new CustomEvent('webeeblocks-debug-active', { detail: {
        path: detail.path, kind: detail.node && detail.node.kind, blockId: detail.blockId, blockType: block ? block.type : null
      }}));
    },
    onPause: function(detail) {
      debugCurrentBlockId = detail.blockId || null;
      if (debugFollowExecution) showDebugCurrentBlock(false);
      document.getElementById('debugState').textContent = detail.reason === 'breakpoint' ? 'Point d’arrêt' : 'En pause'; setDebugControls(true); updateRuntimeActions();
      window.dispatchEvent(new CustomEvent('webeeblocks-debug-paused', {detail: detail}));
    },
    onResume: function(detail) {
      document.getElementById('debugState').textContent = 'Exécution'; setDebugControls(false); updateRuntimeActions();
      window.dispatchEvent(new CustomEvent('webeeblocks-debug-resumed', {detail: detail}));
    },
    onSensor: function(detail) {
      renderSensorValues(detail.values);
      window.dispatchEvent(new CustomEvent('webeeblocks-debug-sensor', { detail: {
        path: detail.path, blockId: detail.blockId, direction: detail.direction, value: detail.value
      }}));
    },
    onVariables: function(detail) { renderVariables(detail.values); },
    onFinish: function() {
      debugCurrentBlockId = null;
      document.getElementById('debugState').textContent = 'Observation terminée'; setDebugControls(false);
    }
  });
  document.getElementById('stepNext').addEventListener('click', function() { runtimeDebug.next(); });
  document.getElementById('stepContinue').addEventListener('click', function() { runtimeDebug.continueRun(); });

  // Native Blockly menu before execution; registry preserves built-in and
  // procedure-specific menu entries. No block field or .wbb metadata is changed.
  Blockly.ContextMenuRegistry.registry.register({
    id: 'webeeblocks-toggle-breakpoint',
    scopeType: Blockly.ContextMenuRegistry.ScopeType.BLOCK,
    weight: 25,
    preconditionFn: function(scope) {
      var block = scope.block;
      return block && block.workspace === workspace && block.type !== 'procedures_defnoreturn' &&
        runtimeDebug && !runtimeRunning ? 'enabled' : 'hidden';
    },
    displayText: function(scope) {
      return runtimeDebug.hasBreakpoint(scope.block.id) ? 'Retirer le point d’arrêt' : 'Ajouter un point d’arrêt';
    },
    callback: function(scope) { runtimeDebug.toggleBreakpoint(scope.block.id); }
  });

  // Blockly 13 deliberately suppresses its own menu on a read-only workspace.
  // During a debugger pause, offer the same single action on right-click;
  // never make the Blockly program editable while a flight is in progress.
  var breakpointMenu = document.createElement('button');
  breakpointMenu.id = 'debugBreakpointMenu';
  breakpointMenu.type = 'button';
  breakpointMenu.hidden = true;
  breakpointMenu.className = 'webee-debug-breakpoint-menu';
  document.body.appendChild(breakpointMenu);
  function closeBreakpointMenu() { breakpointMenu.hidden = true; }
  breakpointMenu.addEventListener('click', function() {
    if (!breakpointMenu.hidden && runtimeDebug && runtimeDebug.waiter)
      runtimeDebug.toggleBreakpoint(breakpointMenu.dataset.blockId);
    closeBreakpointMenu();
  });
  window.addEventListener('click', closeBreakpointMenu);
  window.addEventListener('keydown', function(event) { if (event.key === 'Escape') closeBreakpointMenu(); });
  var blocklyView = document.getElementById('blocklyDiv');
  blocklyView.addEventListener('contextmenu', function(event) {
    if (!runtimeDebug || !runtimeDebug.enabled || !runtimeDebug.waiter ||
        !workspace || !workspace.isReadOnly || !workspace.isReadOnly()) return;
    // Resolve the innermost real block (expressions are nested SVG groups).
    var clicked = null;
    workspace.getAllBlocks(false).forEach(function(block) {
      var svg = block && block.getSvgRoot && block.getSvgRoot();
      if (svg && svg.contains(event.target) && (!clicked ||
          clicked.getSvgRoot().contains(svg))) clicked = block;
    });
    if (!clicked || clicked.type === 'procedures_defnoreturn') return;
    event.preventDefault();
    event.stopPropagation();
    breakpointMenu.dataset.blockId = clicked.id;
    breakpointMenu.textContent = runtimeDebug.hasBreakpoint(clicked.id) ?
      'Retirer le point d’arrêt' : 'Ajouter un point d’arrêt';
    breakpointMenu.style.left = Math.max(4, Math.min(event.clientX, window.innerWidth - 230)) + 'px';
    breakpointMenu.style.top = Math.max(4, Math.min(event.clientY, window.innerHeight - 46)) + 'px';
    breakpointMenu.hidden = false;
    breakpointMenu.focus();
  }, true);
  document.getElementById('debugShowCurrent').addEventListener('click', function() {
    if (this.disabled) return;
    debugFollowExecution = true;
    showDebugCurrentBlock(true);
  });
  // Capture genuine student navigation, not viewport events generated by centerOnBlock().
  var view = document.getElementById('blocklyDiv');
  view.addEventListener('pointerdown', markManualDebugNavigation, true);
  view.addEventListener('wheel', markManualDebugNavigation, {capture: true, passive: true});
}

function userStoppedError() {
  var error = new Error('Runtime v2 simulation stopped by user');
  error.code = 'USER_STOPPED';
  return error;
}

function serializedWorkspace() {
  if (!workspace || !Blockly.serialization || !Blockly.serialization.workspaces)
    throw new Error('Blockly workspace serialization unavailable');
  return JSON.stringify(Blockly.serialization.workspaces.save(workspace));
}

async function stopSimulation() {
  if (!canStopSimulation()) return false;
  runtimeStopPending = true;
  runtimeStopRequested = true;
  updateRuntimeActions();
  setDebugControls(false);
  if (runtimeDebug) runtimeDebug.cancel();
  runtimeStopCompletion = finishManualStop();
  return runtimeStopCompletion;
}

async function finishManualStop() {
  try {
    await runtimeBackend.stopSimulation();
    if (robotWindow && robotWindow.transportClosed) throw new Error('Robot Window transport closed');
    runtimeTerminal = true;
    setRuntimeFailure(userStoppedError());
    return true;
  } catch (error) {
    runtimeSafetyUnknown = true;
    runtimeTerminal = true;
    setRuntimeFailure(error);
    return false;
  } finally {
    runtimeStopPending = false;
    updateRuntimeActions();
  }
}

async function resetSimulation() {
  // RESET during a debugger wait must first obtain the ordinary native STOP ACK.
  // No direct native RESET while an attempt is running or its outcome is pending.
  if (!canManuallyResetSimulation()) return;
  if (runtimeRunning) {
    var executionSettled = runtimeExecutionSettled;
    if (await stopSimulation() !== true) return;
    if (executionSettled) await executionSettled;
  }
  if (canManuallyResetSimulation()) await resetTerminalSimulation();
}

// Scene preparation already owns the project operation. It may reset a
// terminal attempt under that ownership but cannot stop an active attempt.
async function resetTerminalSimulation() {
  if (!resetPrerequisitesMet() || runtimeRunning || !runtimeTerminal) return;
  if (!supportsSimulationReset()) {
    setRuntimeFailure(new Error('Simulation reset unavailable'));
    return;
  }
  var before = serializedWorkspace();
  var profile = runtimeProfile;
  runtimeResetPending = true;
  updateRuntimeActions();
  setDebugControls(false);
  setRuntimeStatus('RÉINITIALISATION', 'Retour à l’état initial de la simulation');
  try {
    await runtimeBackend.resetSimulation();
    if (robotWindow && robotWindow.transportClosed) throw new Error('Robot Window transport closed');
    var after = serializedWorkspace();
    if (after !== before)
      throw new Error('Simulation reset changed Blockly workspace');
    if (runtimeProfile !== profile)
      throw new Error('Simulation reset changed activity profile');
    runtimeTerminal = false;
    runtimeStopRequested = false;
    runtimeSafetyUnknown = false;
    renderSensorValues({});
    renderVariables(null);
    if (runtimeDebug) runtimeDebug.finish();
    document.getElementById('debugState').textContent = 'Observation inactive';
  } catch (error) {
    runtimeTerminal = true;
    setRuntimeFailure(error);
    return;
  } finally {
    runtimeResetPending = false;
    setDebugControls(false);
    updateRuntimeActions();
  }
  // The synchronous status listeners recompute project/context actions.
  // Publish READY only after the native reset and its local guard are settled.
  setRuntimeStatus('PRÊT', 'Simulation réinitialisée');
  window.dispatchEvent(new CustomEvent('webeeblocks-runtime-v2-reset', {detail: {workspacePreserved: true}}));
}

async function runProgram() {
  if (!canRunProgram()) return;
  var submit = document.getElementById('submit');
  var stepMode = document.getElementById('stepMode');
  var debugRequested = stepMode.checked === true;
  if (debugRequested && (!runtimeBackend.capabilities || runtimeBackend.capabilities.simulationDebug !== true)) {
    setRuntimeFailure(new Error('Simulation step debug unavailable'));
    return;
  }
  submit.disabled = true;
  var settleExecution;
  runtimeExecutionSettled = new Promise(function(resolve) { settleExecution = resolve; });
  runtimeTerminal = false;
  runtimeStopRequested = false;
  runtimeStopCompletion = null;
  var originalHooks = runtimeDebug ? runtimeDebug.begin(debugRequested) : null;
  var takeoffRequested = false;
  var hooks = Object.assign({}, originalHooks || {});
  hooks.beforeStep = async function(detail) {
    if (originalHooks && typeof originalHooks.beforeStep === 'function')
      await originalHooks.beforeStep(detail);
    // Immediately before native TAKEOFF, not at AST-parse time.
    if (detail && detail.role === 'statement' && detail.node && detail.node.kind === 'takeoff')
      takeoffRequested = true;
  };
  try {
    await WebeeBlocksActivityContract.execute(runtimeProfile, workspace, WebeeBlocksSemanticAst, WebeeBlocksInterpreter, runtimeBackend, {
      maxSteps: runtimeProfile.runtime.maxSteps || 1000,
      preserveWorkspace: portableProjectWorkspace(),
      hooks: hooks,
      onAst: function(ast) {
        if (robotWindow && robotWindow.transportClosed) throw new Error('Robot Window transport closed');
        window.dispatchEvent(new CustomEvent('webeeblocks-runtime-v2-ast', {detail: ast}));
        runtimeRunning = true; setDebugControls(false); setRuntimeStatus('EXÉCUTION', 'Programme en cours — vol non confirmé');
      }
    });
    if (runtimeStopRequested) throw userStoppedError();
    runtimeRunning = false;
    runtimeTerminal = true;
    runtimeOutcomePending = true;
    updateRuntimeActions();
    var missionOutcome = await WebeeBlocksRuntimeOutcome.evaluateMission(runtimeProfile, runtimeBackend);
    if (missionOutcome)
      setRuntimeStatus(missionOutcome.state, missionOutcome.detail);
    else
      setRuntimeStatus('TERMINÉ', 'Programme exécuté');
  } catch (error) {
    var retryable = WebeeBlocksRuntimeOutcome.isRetryable(error);
    runtimeRunning = false;
    runtimeOutcomePending = true;
    updateRuntimeActions();
    if (runtimeStopRequested) {
      // Manual STOP owns recovery, including its unknown-outcome fence.
      // A concurrent student error must not resend the native command or
      // overwrite the manual STOP result before it has settled.
      runtimeTerminal = true;
      if (runtimeStopCompletion) await runtimeStopCompletion;
      return;
    }
    // A refused vertical command has no effect, but the preceding TAKEOFF may
    // still be airborne. Only the simulation recovery contract authorizes STOP.
    var verticalRefused = error && error.code === 'VERTICAL_LIMIT' && runtimeBackend &&
      runtimeBackend.capabilities && runtimeBackend.capabilities.simulationStop === true &&
      runtimeBackend.capabilities.simulationReset === true;
    // Native PAUSE/RESUME recovery also applies before the first TAKEOFF.
    // The observer reports failure; only this execution owner may send STOP.
    var nativeDebugUnconfirmed = error && error.code === 'NATIVE_DEBUG_UNCONFIRMED';
    if (nativeDebugUnconfirmed ||
        ((WebeeBlocksRuntimeOutcome.requiresSafeStop(error) || verticalRefused) && takeoffRequested)) {
      // Never retry or RESET before STOP ACK after a recoverable execution error.
      try {
        if (!runtimeBackend || !runtimeBackend.capabilities ||
            runtimeBackend.capabilities.simulationStop !== true ||
            typeof runtimeBackend.stopSimulation !== 'function')
          throw new Error('Safe recovery requires native simulation STOP');
        await runtimeBackend.stopSimulation();
        runtimeTerminal = true;
      } catch (stopError) {
        runtimeSafetyUnknown = true;
        runtimeTerminal = true;
        console.error('Original student program failure', error);
        error = stopError;
      }
    } else {
      runtimeTerminal = !retryable;
    }
    var missionFailure = runtimeStopRequested ? null :
      await WebeeBlocksRuntimeOutcome.readMissionFailure(runtimeProfile, runtimeBackend, error);
    setRuntimeFailure(error, missionFailure);
  } finally {
    runtimeOutcomePending = false;
    // The terminal status is emitted before this flag clears; notify the
    // project UI so it can restore Blockly editing only after adjudication.
    window.dispatchEvent(new CustomEvent('webeeblocks-runtime-v2-outcome-settled'));
    if (runtimeDebug) runtimeDebug.finish();
    stepMode.disabled = false;
    updateRuntimeActions();
    settleExecution();
    runtimeExecutionSettled = null;
  }
}

function activatePrimaryExecution() {
  return runtimeRunning ? stopSimulation() : runProgram();
}

function isPureVisualWorkspaceMove(event) {
  return !!(event && event.type === Blockly.Events.BLOCK_MOVE &&
    event.oldParentId == null && event.newParentId == null);
}
function portableProjectWorkspace() {
  var manager = window.WebeeBlocksProjectManager;
  return !!(manager && typeof manager.hasPortableImport === 'function' && manager.hasPortableImport());
}
function onWorkspaceChange(event) {
  if (event && event.type === Blockly.Events.BLOCK_DELETE && runtimeDebug)
    runtimeDebug.pruneBreakpoints();
  if (!event || event.isUiEvent === true || event.type === Blockly.Events.UI ||
      event.type === Blockly.Events.VIEWPORT_CHANGE || isPureVisualWorkspaceMove(event)) return;
  try {
    if (event.type === Blockly.Events.BLOCK_CREATE)
      profileFieldOptions.applyWorkspace(workspace);
    var manager = window.WebeeBlocksProjectManager;
    WebeeBlocksActivityContract.applyFieldBounds(runtimeProfile, workspace,
      portableProjectWorkspace() || !!(manager && manager.isApplying && manager.isApplying()));
  } catch (error) { console.error(error); }
  // Document edits do not own modern native-session presentation. In every
  // composition an unknown STOP must retain its authoritative warning.
  if (!WebeeBlocksActivities.PROJECT_DOCUMENT && !runtimeSafetyUnknown && !runtimeRunning && runtimeTerminal)
    document.getElementById('runtimeDetail').textContent = 'Programme modifié — réinitialisez la simulation avant de relancer';
}
function wireWorkspaceControls() {
  document.getElementById('zoomIn').addEventListener('click', function() { markManualDebugNavigation(); workspace.zoomCenter(1); });
  document.getElementById('zoomOut').addEventListener('click', function() { markManualDebugNavigation(); workspace.zoomCenter(-1); });
  document.getElementById('zoomFit').addEventListener('click', function() { markManualDebugNavigation(); workspace.zoomToFit(); });
  document.getElementById('zoomReset').addEventListener('click', function() {
    markManualDebugNavigation();
    workspace.setScale(WEBEEBLOCKS_WORKSPACE_SCALE); if (typeof workspace.scrollCenter === 'function') workspace.scrollCenter();
  });
  document.getElementById('resetSimulation').addEventListener('click', resetSimulation);
  var legacyStop = document.getElementById('stopSimulation');
  if (legacyStop) legacyStop.addEventListener('click', stopSimulation);
}

function failRuntimeStartup(error) {
  // The modern Grand Prix document can outlive a failed initial connection.
  // Revoke the active backend reference before publishing the error. A late
  // READY from that abandoned backend must not re-enable flight on Save/Open.
  if (WebeeBlocksActivities.PROJECT_DOCUMENT) {
    runtimeBackend = null;
    if (robotWindow && !robotWindow.transportClosed) robotWindow.endSession('STARTUP_FAILED');
  }
  setRuntimeFailure(error);
}

window.onload = async function() {
  var classroom = window.WebeeBlocksClassroomContexts;
  profileFieldOptions = WebeeBlocksActivityProfiles.createFieldOptionController(classroom ? WebeeBlocksActivities.PROJECT_DOCUMENT : WebeeBlocksActivities.DOCUMENT, WebeeBlocksActivities.BLOCK_CATALOG, Blockly);
  runtimeProfile = WebeeBlocksActivityProfiles.resolveById(WebeeBlocksActivities.DOCUMENT, typeof WebeeBlocksInitialActivityId === 'string' ? WebeeBlocksInitialActivityId : 'reactive-obstacle-v2', WebeeBlocksActivities.BLOCK_CATALOG);
  profileFieldOptions.setProfile(runtimeProfile, null);
  document.getElementById('activityTitle').textContent = classroom ? 'WebeeBlocks' : runtimeProfile.brief.title;
  document.getElementById('activityGoal').textContent = classroom ? '' : (runtimeProfile.brief.mission || runtimeProfile.brief.goal || '');
  applySemanticBuiltinStyles();
  workspace = Blockly.inject('blocklyDiv', {
    toolbox: classroom ? {kind:'categoryToolbox',contents:[]} : buildToolbox(runtimeProfile), renderer: 'zelos', theme: WebeeBlocksStudentTheme, scrollbars: true,
    move: {scrollbars: true, drag: true, wheel: true},
    zoom: {controls: false, wheel: true, startScale: WEBEEBLOCKS_WORKSPACE_SCALE, maxScale: 1.40, minScale: 0.55, scaleSpeed: 1.10, pinch: true},
    // Media and RobotWindow belong to the same immutable script origin, not
    // necessarily to the writable Webots session document.
    trashcan: true, media: new URL('vendor/media/', WEBEEBLOCKS_MAIN_SCRIPT_URL).href, sounds: false
  });
  if (typeof workspace.registerButtonCallback !== 'function' || !Blockly.Variables || typeof Blockly.Variables.createVariableButtonHandler !== 'function')
    throw new Error('Blockly variable creation callback unavailable');
  workspace.registerButtonCallback(WEBEEBLOCKS_CREATE_VARIABLE_CALLBACK, function() {
    Blockly.Variables.createVariableButtonHandler(workspace);
  });
  if (typeof workspace.registerToolboxCategoryCallback === 'function') workspace.registerToolboxCategoryCallback('WEBEEBLOCKS_PROCEDURES', function(target) {
    // Retain Blockly's automatic naming/call updates, expose only this profile.
    return Blockly.Procedures.flyoutCategory(target).filter(function(item) {
      return runtimeProfile.toolbox.indexOf(item.type) >= 0;
    });
  });
  profileFieldOptions.applyWorkspace(workspace);
  wireWorkspaceControls(); wireDebugControls(); wireFloatingPanels(); workspace.addChangeListener(onWorkspaceChange);
  window.addEventListener('resize', function() { Blockly.svgResize(workspace); });
  window.dispatchEvent(new CustomEvent('webeeblocks-ui-ready', {detail: {blocklyVersion: Blockly.VERSION, renderer: 'zelos', theme: 'webeeblocksStudent'}}));
  try {
    var modulePromise = import(new URL('./webots/RobotWindow.js', WEBEEBLOCKS_MAIN_SCRIPT_URL).href);
    if (classroom) {
      setRuntimeStatus('INITIALISATION', 'Connexion à Webots');
      classroom.bootPromise=modulePromise.then(module=>classroom.boot(module.default));
      await classroom.bootPromise;
      return; // A recovered flight backend is published only after document restoration.
    }
    var module=await modulePromise;
    robotWindow = new module.default({preserveDocument: !!WebeeBlocksActivities.PROJECT_DOCUMENT,
      documentSession: WebeeBlocksActivities.PROJECT_DOCUMENT ? WebeeBlocksWwiBackend.createDocumentSession() : null});
    runtimeBackend = new WebeeBlocksWwiBackend(robotWindow, {timeoutMs: 35000, simulationDebug: true, simulationReset: true, simulationStop: true, simulationScenes: true});
    robotWindow.receive = receiveMessage;
    if (WebeeBlocksActivities.PROJECT_DOCUMENT)
      robotWindow.addCloseListener(function() {
        runtimeSafetyUnknown = true;
        runtimeTerminal = true;
        if (runtimeRunning && runtimeDebug) runtimeDebug.cancel();
        setDebugControls(false);
        setRuntimeFailure(new Error('Robot Window transport closed'));
      });
    setRuntimeStatus('INITIALISATION', 'Connexion à la simulation');
    await runtimeBackend.waitUntilReady();
    if (runtimeBackend.capabilities && runtimeBackend.capabilities.simulationDebug === true) document.getElementById('debugPanel').hidden = false;
    updateRuntimeActions();
    setRuntimeStatus('PRÊT', 'Simulation connectée');
  } catch (error) { failRuntimeStartup(error); }
};

document.getElementById('submit').onclick = activatePrimaryExecution;
