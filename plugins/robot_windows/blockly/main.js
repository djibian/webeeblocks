// Witness only: use the same pinned Blockly vendor as the current product.
if (Blockly.VERSION !== '13.2.1')
    throw new Error('Unsupported Blockly version for the Crazyflie V1 witness');

var crazyflieRuntimeState = "WAITING";
var webeeblocksChallengeState = "READY";
var blocklyDomainEditSeen = false;

function ensureChallengePanel() {
    var panel = document.getElementById('webeeblocksChallenge');
    if (panel)
        return panel;
    panel = document.createElement('div');
    panel.id = 'webeeblocksChallenge';
    panel.style.display = 'flex';
    panel.style.gap = '18px';
    panel.style.alignItems = 'center';
    panel.style.padding = '8px 12px';
    panel.style.margin = '4px 0 8px 0';
    panel.style.border = '1px solid #bbb';
    panel.style.borderRadius = '6px';
    panel.style.fontFamily = 'sans-serif';
    panel.innerHTML = '<strong>Défi</strong>' +
        '<span>État : <b id="webeeblocksChallengeState">PRÊT</b></span>' +
        '<span>Résultat : <b id="webeeblocksChallengeResult">—</b></span>' +
        '<span>Temps : <b id="webeeblocksChallengeTime">—</b></span>';
    var container = document.getElementById('blocklyContainer');
    if (container && container.parentNode)
        container.parentNode.insertBefore(panel, container);
    return panel;
}

function setChallengeDisplay(state, result, elapsed) {
    ensureChallengePanel();
    webeeblocksChallengeState = state;
    var stateNode = document.getElementById('webeeblocksChallengeState');
    var resultNode = document.getElementById('webeeblocksChallengeResult');
    var timeNode = document.getElementById('webeeblocksChallengeTime');
    if (stateNode)
        stateNode.textContent = state === 'RUNNING' ? 'EN VOL' : (state === 'FINISHED' ? 'TERMINÉ' : 'PRÊT');
    if (resultNode)
        resultNode.textContent = result || '—';
    if (timeNode)
        timeNode.textContent = elapsed === null || elapsed === undefined ? '—' : Number(elapsed).toFixed(2) + ' s';
    window.dispatchEvent(new CustomEvent('webeeblocks-challenge', {
        detail: {state: state, result: result || null, elapsed: elapsed === undefined ? null : elapsed}
    }));
}

function challengeResultLabel(status) {
    if (status === 'SUCCESS') return 'RÉUSSI';
    if (status === 'COLLISION') return 'COLLISION';
    if (status === 'GATE_MISSED') return 'PASSAGE MANQUÉ';
    return status;
}

function handleChallengeMessage(value) {
    if (typeof value !== 'string' || value.indexOf('WEBEEBLOCKS_CHALLENGE_V1 ') !== 0)
        return false;
    if (value === 'WEBEEBLOCKS_CHALLENGE_V1 START') {
        setChallengeDisplay('RUNNING', null, 0);
        return true;
    }
    var tick = value.match(/^WEBEEBLOCKS_CHALLENGE_V1 TICK elapsed=([0-9]+(?:\.[0-9]+)?)$/);
    if (tick) {
        if (webeeblocksChallengeState === 'RUNNING')
            setChallengeDisplay('RUNNING', null, Number(tick[1]));
        return true;
    }
    var result = value.match(/^WEBEEBLOCKS_CHALLENGE_V1 RESULT (SUCCESS|COLLISION|GATE_MISSED) elapsed=([0-9]+(?:\.[0-9]+)?)$/);
    if (result) {
        setChallengeDisplay('FINISHED', challengeResultLabel(result[1]), Number(result[2]));
        return true;
    }
    return true;
}

function isCrazyflieWorkspace() {
    var topBlocks = workspace.getTopBlocks(true);
    return topBlocks.length === 1 && topBlocks[0].type.indexOf('webeeblocks_') === 0;
}

function submitCrazyflieMission() {
    if (!window.robotWindow || typeof window.robotWindow.send !== 'function')
        throw new Error('Crazyflie runtime transport is not ready');
    if (crazyflieRuntimeState !== 'WAITING')
        throw new Error('Crazyflie mission is already pending, running, or recovering');
    var message = WebeeBlocksCrazyflie.workspaceToMissionMessage(workspace);
    crazyflieRuntimeState = 'PENDING';
    blocklyDomainEditSeen = false;
    try {
        window.robotWindow.send(message);
    } catch (error) {
        crazyflieRuntimeState = 'WAITING';
        throw error;
    }
}

function convertCode() {
    // The Pioneer XML/Python/WebSocket product is archived. This remaining
    // window is a Crazyflie V1 WWI witness, never a fallback Python executor.
    if (!isCrazyflieWorkspace()) {
        console.error('Unsupported workspace for the Crazyflie V1 mission');
        return;
    }
    try {
        submitCrazyflieMission();
    } catch (error) {
        console.error(error);
    }
}
function realTimeUpdate(event) {
    // Keep retry intent in the primary domain listener; UI-only events must
    // never clear a terminal result or unlock transport.
    if (event && event.isUiEvent !== true && event.type !== Blockly.Events.UI &&
        webeeblocksChallengeState === 'FINISHED' &&
        (crazyflieRuntimeState === 'WAITING' || crazyflieRuntimeState === 'RECOVERING')) {
        blocklyDomainEditSeen = true;
        setChallengeDisplay('READY', null, null);
    }

}

function receiveMessage(value) {
    console.log(value);
    if (handleChallengeMessage(value)) {
        window.dispatchEvent(new CustomEvent('webeeblocks-wwi', {detail: value}));
        return;
    }
    var acknowledgeDone = false;
    if (typeof value === 'string' && value.indexOf('WEBEEBLOCKS_MISSION_V1 ') === 0) {
        if (value === 'WEBEEBLOCKS_MISSION_V1 ACK') {
            if (crazyflieRuntimeState === 'PENDING')
                crazyflieRuntimeState = 'RUNNING';
        } else if (value === 'WEBEEBLOCKS_MISSION_V1 DONE') {
            // DONE means the mission is terminal, but the vehicle is not yet
            // guaranteed to have completed its physical reset/rearm sequence.
            crazyflieRuntimeState = 'RECOVERING';
            acknowledgeDone = true;
        } else if (value === 'WEBEEBLOCKS_MISSION_V1 RUNTIME_READY') {
            if (crazyflieRuntimeState === 'RECOVERING') {
                crazyflieRuntimeState = 'WAITING';
                if (blocklyDomainEditSeen && webeeblocksChallengeState === 'FINISHED')
                    setChallengeDisplay('READY', null, null);
            }
        } else if (value.indexOf('WEBEEBLOCKS_MISSION_V1 ERR ') === 0) {
            // BUSY can be the response to a second transport-level probe while an
            // already accepted mission is still active. Never let it unlock Submit.
            if (value !== 'WEBEEBLOCKS_MISSION_V1 ERR BUSY' && crazyflieRuntimeState === 'PENDING')
                crazyflieRuntimeState = 'WAITING';
        }
    }
    window.dispatchEvent(new CustomEvent('webeeblocks-wwi', {detail: value}));
    if (acknowledgeDone && window.robotWindow && typeof window.robotWindow.send === 'function') {
        window.robotWindow.send('WEBEEBLOCKS_MISSION_V1 DONE_ACK');
        window.dispatchEvent(new CustomEvent('webeeblocks-runtime', {detail: 'DONE_ACK_SENT'}));
    }
}

function onResize(e) {
    Blockly.svgResize(workspace);
}

document.getElementById("submit").onclick = convertCode;

document.getElementById("submit").disabled = true;

document.getElementById("projectTitle").addEventListener("keydown", (e) => {
    if(e.key === "Enter") e.preventDefault();
});

window.onload = async function() {
    ensureChallengePanel();
    setChallengeDisplay('READY', null, null);
    const module = await import('../blockly_v2/webots/RobotWindow.js');
    window.robotWindow = new module.default();
    window.robotWindow.receive = receiveMessage;
    // Submit is enabled only once the WWI transport is installed.
    document.getElementById("submit").disabled = false;
}

var workspace = Blockly.inject('blocklyDiv', {
    toolbox: {
        kind: 'categoryToolbox',
        contents: [{kind: 'category', name: 'Crazyflie', colour: '20',
            contents: ['takeoff', 'forward', 'turn', 'land'].map(
                name => ({kind: 'block', type: 'webeeblocks_' + name}))}]
    },
    renderer: 'zelos',
    scrollbars: true,
    sounds: false,
    media: '../blockly_v2/vendor/media/'
});
Blockly.svgResize(workspace);
workspace.addChangeListener(realTimeUpdate);
