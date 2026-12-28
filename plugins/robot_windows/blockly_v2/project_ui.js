(function() {
  'use strict';

  var manager = null;
  var supported = false;
  var runtimeLocked = false;
  var brokerTransport = null;
  var classroom = window.WebeeBlocksClassroomContexts;
  var classroomBrowserTransport = null;
  var draftEnabled=false;
  var documentState = null;
  var draftUnavailable = false;

  function classroomChoiceLabel(choice) {
    return choice.activity===0?'Vol libre':'A'+choice.activity+' — parcours '+choice.variant;
  }

  // A file outcome and the last recovery write are independent facts.
  // Project them in the existing status, without advising a retry after
  // an error whose consequences are not confirmed.
  function renderFileState() {
    var target = document.getElementById('projectFileState');
    if (!target) return;
    var text = documentState ? documentState.text : '';
    var error = documentState && documentState.error;
    if (draftUnavailable) {
      var warning = 'Récupération automatique indisponible' +
        (error ? '.' : ' : enregistrez votre programme.');
      text = text ? text + ' — ' + warning : warning;
    }
    target.textContent = text;
    target.dataset.error = error || draftUnavailable ? 'true' : 'false';
  }

  function fileState(text, error) {
    documentState = {text:text, error:!!error};
    renderFileState();
  }

  function setDraftUnavailable(value) {
    if (draftUnavailable === value) return;
    draftUnavailable = value;
    renderFileState();
  }

  function diagnostic(operation, error) {
    console.error('WebeeBlocks project ' + operation + ' failed', error);
    window.dispatchEvent(new CustomEvent('webeeblocks-project-file-diagnostic', {
      detail: {
        operation: operation,
        technicalMessage: error && error.message ? error.message : String(error)
      }
    }));
  }

  function isCancellation(error) {
    if (typeof WebeeBlocksProjectFiles.isCancellation === 'function')
      return WebeeBlocksProjectFiles.isCancellation(error);
    return !!error && (error.name === 'AbortError' || error.code === 20) &&
      !error.rollbackError && !error.abortError && !error.sceneRestorationError;
  }

  function isDecisionPupilProfile(profile) {
    return !!profile && profile.id === 'progression-decision-h-v1';
  }
  function isMiniGrandPrixPupilProfile(profile) {
    return !!profile && profile.id === 'progression-mini-grand-prix-v1';
  }
  function switchableScenes(profile) {
    if (isDecisionPupilProfile(profile))
      return ['decision-h-a-v1','decision-h-b-v1'];
    if (isMiniGrandPrixPupilProfile(profile))
      return ['mini-grand-prix-l-v1','mini-grand-prix-r-v1'];
    return null;
  }

  function documentRuntimeLocked() {
    // STOP status may precede the interrupted interpreter's settlement.
    // The evaluator may also still own an attempt after execution finishes.
    return runtimeLocked ||
      (typeof runtimeRunning !== 'undefined' && runtimeRunning === true) ||
      (typeof runtimeOutcomePending !== 'undefined' && runtimeOutcomePending === true);
  }

  function projectDependencies() {
    return {
      Blockly: Blockly,
      profiles: WebeeBlocksActivityProfiles,
      activitiesDocument: WebeeBlocksActivities.DOCUMENT,
      portableActivitiesDocument: WebeeBlocksActivities.PROJECT_DOCUMENT,
      blockCatalog: WebeeBlocksActivities.BLOCK_CATALOG,
      semanticAst: WebeeBlocksSemanticAst,
      activityContract: WebeeBlocksActivityContract
    };
  }

  // Emergency recovery is not Save: it neither writes nor adopts a target.
  function recoveryAvailable() {
    return !!WebeeBlocksActivities.PROJECT_DOCUMENT && !!workspace && !!runtimeProfile &&
      !supported && document.body.dataset.projectFileMode === 'unavailable';
  }

  function bindDocumentRecovery() {
    if (!WebeeBlocksActivities.PROJECT_DOCUMENT) return;
    var button = document.getElementById('projectRecover');
    var dialog = document.getElementById('projectRecoveryDialog');
    var text = document.getElementById('projectRecoveryText');
    var download = document.getElementById('projectRecoveryDownload');
    if (!button || !dialog || !text) return;
    var recoveryUrl = null;
    function releaseRecoveryDownload() {
      if (!download) return;
      download.hidden = true;
      download.removeAttribute('href');
      if (recoveryUrl !== null) {
        var url = recoveryUrl;
        recoveryUrl = null;
        // A click may have handed the file asynchronously to the browser.
        window.setTimeout(function() { window.URL.revokeObjectURL(url); }, 1000);
      }
    }
    function offerRecoveryDownload() {
      if (!download || !('download' in download) || !dialog.open || !text.value ||
          typeof window.Blob !== 'function' || !window.URL ||
          typeof window.URL.createObjectURL !== 'function' ||
          typeof window.URL.revokeObjectURL !== 'function' ||
          typeof window.setTimeout !== 'function') return;
      try {
        recoveryUrl = window.URL.createObjectURL(new window.Blob([text.value], {type:'application/octet-stream'}));
        download.href = recoveryUrl;
        download.hidden = false;
      } catch (error) {
        releaseRecoveryDownload(); // Text recovery remains available.
      }
    }
    if (download) {
      download.hidden = true;
      download.addEventListener('click', function(event) {
        if (!dialog.open || !text.value || recoveryUrl === null) event.preventDefault();
      });
    }
    dialog.addEventListener('close', function() {
      // A queued close may belong to a previous opening.
      if (dialog.open) return;
      text.value = '';
      releaseRecoveryDownload();
    });
    button.addEventListener('click', function() {
      if (!recoveryAvailable() || runtimeProjectPending || documentRuntimeLocked() || dialog.open) return;
      releaseRecoveryDownload(); // Retire any prior opening before a queued close arrives.
      try {
        // A former portable Open must retain the manager's source-profile
        // validation. Never fall back to a different profile on its failure.
        text.value = manager ? manager.encodeCurrent() :
          WebeeBlocksProjectFiles.encodeProject(runtimeProfile, workspace, projectDependencies());
        dialog.showModal();
        text.select();
        offerRecoveryDownload();
      } catch (error) {
        text.value = '';
        if (dialog.open) dialog.close();
        diagnostic('recovery', error);
        fileState('Récupération du document impossible. Gardez cette fenêtre ouverte et prévenez votre enseignant.', true);
      }
    });
  }

  function renderButtons() {
    var activity = document.getElementById('projectActivity');
    var newProject = document.getElementById('projectNew');
    var open = document.getElementById('projectOpen');
    var save = document.getElementById('projectSave');
    var saveAs = document.getElementById('projectSaveAs');
    var editorReadOnly = documentRuntimeLocked();
    if (classroom && !classroom.choice && !classroom.editorReady) editorReadOnly = true;
    var locked = runtimeProjectPending || !supported || editorReadOnly;
    var blocklyDiv = document.getElementById('blocklyDiv');
    // Blockly 13's native read-only mode blocks editing while keeping its scrollbars live.
    // Project transactions still require a fully inert editor.
    if (workspace && typeof workspace.setIsReadOnly === 'function' && typeof workspace.isReadOnly === 'function') {
      if (workspace.isReadOnly() !== editorReadOnly) workspace.setIsReadOnly(editorReadOnly);
      if (blocklyDiv) blocklyDiv.inert = runtimeProjectPending;
    } else if (blocklyDiv) blocklyDiv.inert = runtimeProjectPending || editorReadOnly; // Fail closed.
    if (activity) {
      // Offer only published projects compatible with the current Webots
      // world. The strict validation in project_files.js remains authoritative.
      var compatible = progressionProfiles();
      activity.disabled = classroom ? !manager || !classroom.editorReady || runtimeProjectPending || !classroom.canChoose() : locked || compatible.length === 0;
      activity.title = classroom ? (classroom.canChoose() ? '' : 'Contexte indisponible ou simulation à réinitialiser') :
        (compatible.length ? '' : 'Aucune activité publiée pour ce monde de simulation');
    }
    if (newProject) {
      newProject.hidden = !classroom;
      newProject.disabled = !classroom || !manager || runtimeProjectPending || editorReadOnly;
    }
    if (open) open.disabled = locked;
    if (saveAs) saveAs.disabled = locked;
    if (save) save.disabled = locked || !manager || !manager.hasCurrentTarget();
    var recover = document.getElementById('projectRecover');
    if (recover) {
      recover.hidden = !recoveryAvailable();
      recover.disabled = recover.hidden || runtimeProjectPending || editorReadOnly;
    }
    var variant = document.getElementById('activityVariant');
    if (variant) {
      var simulation = typeof runtimeBackend !== 'undefined' && runtimeBackend &&
        runtimeBackend.capabilities && runtimeBackend.capabilities.simulationScenes === true;
      var pair = switchableScenes(runtimeProfile);
      var active = !!simulation && !!pair && pair.indexOf(runtimeProfile.runtime.scene) >= 0;
      variant.hidden = !active;
      variant.disabled = locked || !active || runtimeRunning || runtimeResetPending ||
        runtimeStopPending || runtimeScenePending;
      if (active) {
        if (isDecisionPupilProfile(runtimeProfile))
          variant.textContent = runtimeProfile.runtime.scene === 'decision-h-b-v1' ?
            'Parcours B — changer' : 'Parcours A — changer';
        else
          variant.textContent = runtimeProfile.runtime.scene === 'mini-grand-prix-r-v1' ?
            'Parcours droite — changer' : 'Parcours gauche — changer';
      }
    }
  }

  function persistDraft() {
    if(!classroom || !draftEnabled || !manager || runtimeProjectPending || manager.isApplying())return;
    try {
      var draft=manager.sessionDraft(classroom.storageKey+'-target');
      // The manager owns the target's broker identity even when the WWI
      // connection has already closed or a different context is being admitted.
      if(!classroom.identity && !manager.hasCurrentTarget() && draft.name) {
        var previous=JSON.parse(window.sessionStorage.getItem(classroom.storageKey+'-draft')||'null');
        // A failed admission establishes nothing about the previous broker.
        // Preserve the unconfirmed reference but never expose it to Save.
        if(previous && previous.name===draft.name && previous.reference) {
          draft.reference=previous.reference;draft.brokerEpoch=previous.brokerEpoch;
        }
      }
      window.sessionStorage.setItem(classroom.storageKey+'-draft',JSON.stringify(draft));
      setDraftUnavailable(false);
    }
    catch(error) { diagnostic('session-draft',error);setDraftUnavailable(true); }
  }
  function setRuntimeLocked(locked) {
    runtimeLocked = locked === true;
    renderButtons();
  }

  async function operation(name, action) {
    if (classroom && name === 'activity') {
      if (runtimeProjectPending || documentRuntimeLocked() || !manager || !classroom.editorReady || !classroom.canChoose()) return null;
    } else if (classroom && name === 'new') {
      if (runtimeProjectPending || !manager || !classroom.editorReady || documentRuntimeLocked()) return null;
    } else {
      if (runtimeProjectPending || !supported || documentRuntimeLocked())
        return null;
    }
    // Retain a coherent pre-operation document before locking it. A reload
    // during replacement must not pair an intermediate workspace with the
    // old file target. The finally block persists the settled operation.
    persistDraft();
    runtimeProjectPending = true;
    updateRuntimeActions();
    renderButtons();
    try { return await action(); }
    catch (error) {
      if (!isCancellation(error)) {
        diagnostic(name, error);
        var detail = classroom && name === 'activity' && error && error.code === 'CLASSROOM_CHOICE_REFUSED' ?
          'Parcours non démarré : indisponible ou simulation occupée. Choisissez un autre parcours ou prévenez votre enseignant.' :
          typeof WebeeBlocksProjectFiles.classifyFailure === 'function' ?
          WebeeBlocksProjectFiles.classifyFailure(name, error) :
          (name === 'variant' ? 'Impossible de changer de parcours' :
            ((name === 'open' || name === 'activity') ? 'Impossible d’ouvrir ce projet' : 'Impossible d’enregistrer ce projet')) +
            ' — Prévenez votre enseignant si le problème persiste.';
        fileState(detail, true);
      }
      return null;
    } finally {
      runtimeProjectPending = false;
      persistDraft();
      updateRuntimeActions();
      renderButtons();
    }
  }

  async function documentReplacement(button, name, action) {
    var restoreFocus = document.activeElement === button;
    await operation(name, action);
    // A modal can close while its trigger is disabled. Restore the original
    // keyboard focus only after the operation has unlocked it, and only if
    // the browser did not already place focus on a useful element.
    if (restoreFocus && !button.disabled &&
        document.activeElement === document.body && document.hasFocus()) button.focus();
  }

  function applyProfile(profile, preserveValues) {
    runtimeProfile = profile;
    if (classroom) WebeeBlocksActivities.DOCUMENT.activities = [profile];
    document.getElementById('activityTitle').textContent = profile.brief.visible ? profile.brief.title : 'WebeeBlocks';
    document.getElementById('activityGoal').textContent = profile.brief.visible ? (profile.brief.mission || profile.brief.goal || '') : '';
    if (!profileFieldOptions) throw new Error('activity field-option controller unavailable');
    profileFieldOptions.setProfile(profile, workspace);
    if (workspace && typeof workspace.updateToolbox === 'function') workspace.updateToolbox(buildToolbox(profile));
    profileFieldOptions.applyWorkspace(workspace);
    WebeeBlocksActivityContract.applyFieldBounds(profile, workspace, preserveValues);
  }

  async function prepareProfileScene(profile) {
    if (!runtimeBackend || !runtimeBackend.capabilities || runtimeBackend.capabilities.simulationScenes !== true)
      return; // Existing non-scene test/transport composition is unchanged.
    if (runtimeRunning || runtimeResetPending || runtimeStopPending ||
        runtimeScenePending ||
        (typeof runtimeOutcomePending !== 'undefined' && runtimeOutcomePending === true))
      throw new Error('Simulation occupée');
    if (runtimeTerminal) {
      await resetTerminalSimulation();
      if (runtimeTerminal) throw new Error('Réinitialisation requise');
    }
    runtimeScenePending = true;
    setRuntimeStatus('PRÉPARATION', 'Préparation de l’activité');
    try {
      await runtimeBackend.prepareActivity(profile);
      setRuntimeStatus('PRÊT', 'Activité préparée');
    } catch (error) {
      runtimeTerminal = true;
      setRuntimeFailure(error);
      throw error;
    } finally {
      runtimeScenePending = false;
      updateRuntimeActions();
    }
  }

  function suggestedName() {
    var base = manager && manager.currentName() ? manager.currentName() : runtimeProfile.id;
    return WebeeBlocksProjectFiles.normalizeName(base);
  }

  function waitForRobotWindow(timeoutMs) {
    return new Promise(function(resolve, reject) {
      var deadline = Date.now() + timeoutMs;
      function poll() {
        if (typeof robotWindow !== 'undefined' && robotWindow && typeof robotWindow.send === 'function' && typeof robotWindow.receive === 'function') {
          resolve(robotWindow);
          return;
        }
        if (Date.now() >= deadline) {
          reject(new Error('Robot Window transport unavailable for project files'));
          return;
        }
        setTimeout(poll, 25);
      }
      poll();
    });
  }

  async function waitForSimulationReady() {
    // Browser file APIs can be available before the asynchronous Robot Window
    // import. The existing native scene-authority gate remains mandatory.
    var directRobotWindow = await waitForRobotWindow(5000);
    if (typeof runtimeBackend === 'undefined' || !runtimeBackend || typeof runtimeBackend.waitUntilReady !== 'function')
      throw new Error('Runtime v2 backend unavailable for project files');
    await runtimeBackend.waitUntilReady();
    return directRobotWindow;
  }

  async function createDirectTransport(directRobotWindow, browserTransport, deferReady) {
    browserTransport = browserTransport || WebeeBlocksProjectFiles.createBrowserTransport(window, document);
    if (browserTransport.nativeFileSystemAccess) {
      browserTransport.mode = 'browser-native';
      return browserTransport;
    }

    // The launcher serves classic scripts from a separate origin. The
    // implicit import base can be about:blank, including on Chromium.
    await import(new URL('../blockly/webeeblocks/project_file_wwi_transport.js?rev=20261226-deferred-discovery',
      WEBEEBLOCKS_MAIN_SCRIPT_URL).href);
    if (typeof window.WebeeBlocksProjectFileWwiTransport !== 'function')
      throw new Error('Project file WWI transport module unavailable');
    // The Qt broker also starts only after the Runtime handshake.
    brokerTransport = new window.WebeeBlocksProjectFileWwiTransport(directRobotWindow, {timeoutMs: 5000});

    // RobotWindow has one receive callback. Runtime v2 keeps ownership of the
    // existing handler; the broker consumes only its own prefixed responses and
    // forwards every other message unchanged.
    var runtimeReceive = directRobotWindow.receive;
    var directBroker = brokerTransport;
    // Bind once to the incarnation that issued this transport. Closing its
    // socket or admitting a different world cannot relabel a file reference.
    if (classroom) Object.defineProperty(directBroker, 'brokerEpoch', {value:classroom.identity?.epoch || null});
    directRobotWindow.receive = function(value) {
      if (directBroker.handleMessage(value)) {
        window.dispatchEvent(new CustomEvent('webeeblocks-wwi', {detail: value}));
        return;
      }
      return runtimeReceive.call(directRobotWindow, value);
    };
    if (directRobotWindow.preserveDocument)
      directRobotWindow.addCloseListener(function() {
        if (classroom && directRobotWindow !== runtimeBackend?.robotWindow) return;
        supported = false;
        document.body.dataset.projectFileMode = 'unavailable';
        fileState('Session interrompue. Accès aux fichiers indisponible.', true);
        renderButtons();
      });
    if (!deferReady) {
      await directBroker.waitUntilReady();
      window.WebeeBlocksProjectTransport = directBroker;
    }
    return directBroker;
  }

  // A recovered native context requiring RESET may fence WWI CAPABILITIES
  // until that RESET. Construct the document first; the provider's actual
  // availability controls file buttons, never access to physical RESET.
  function discoverRecoveredBroker(directBroker, wire) {
    var current = () => classroom.wire === wire && brokerTransport === directBroker && !wire.transportClosed;
    var afterReset = () => { discovery = discovery.then(discover); };
    function retire() { window.removeEventListener('webeeblocks-runtime-v2-reset', afterReset); }
    async function discover() {
      if (!current() || directBroker.capabilities) return;
      try {
        // One observation, not an endless BUSY loop waiting on this UI's RESET.
        await directBroker.waitUntilReady(false);
        if (!current()) return;
        window.WebeeBlocksProjectTransport = directBroker;
        supported = true;
        document.body.dataset.projectFileMode = 'wwi';
        window.dispatchEvent(new CustomEvent('webeeblocks-project-files-ready', {
          detail: {nativeFileSystemAccess: true, mode: 'wwi'}
        }));
        renderButtons();
        retire();
      } catch (error) {
        if (current() && error?.code !== 'BUSY') diagnostic('classroom-files', error);
      }
    }
    window.addEventListener('webeeblocks-runtime-v2-reset', afterReset);
    wire.addCloseListener(retire);
    var discovery = discover();
  }

  function markProjectChanged(detail) {
    // Opening another .wbb/activity must never restore old UI-only breakpoints.
    if (typeof runtimeDebug !== 'undefined' && runtimeDebug && typeof runtimeDebug.clearBreakpoints === 'function') runtimeDebug.clearBreakpoints();
    // Only the modern Grand Prix has a singleton session profile plus a
    // separate portable catalogue. Document changes do not publish runtime
    // state, especially not READY or a replacement for an unknown STOP.
    if (WebeeBlocksActivities.PROJECT_DOCUMENT || runtimeSafetyUnknown) return;
    if (runtimeBackend && runtimeBackend.ready) {
      if (runtimeTerminal) {
        document.getElementById('runtimeDetail').textContent = detail + ' — réinitialisez la simulation avant de relancer';
        updateRuntimeActions();
      } else {
        setRuntimeStatus('PRÊT', detail);
      }
    }
  }

  function progressionProfiles() {
    var documentModel = WebeeBlocksActivities && WebeeBlocksActivities.DOCUMENT;
    var activities = documentModel && Array.isArray(documentModel.activities) ? documentModel.activities : [];
    var currentWorld = runtimeProfile && runtimeProfile.world;
    if (typeof currentWorld !== 'string' || !currentWorld) return [];
    return activities.filter(function(profile) {
      return profile && typeof profile.id === 'string' && profile.id.indexOf('progression-') === 0 &&
        profile.starterVisible !== false && profile.world === currentWorld;
    });
  }

  function chooseActivityProfile() {
    return new Promise(function(resolve, reject) {
      if (typeof HTMLDialogElement === 'undefined') {
        reject(new Error('sélecteur d’activité indisponible dans ce navigateur'));
        return;
      }

      var profiles;
      try { profiles = classroom ? classroom.catalog : progressionProfiles(); }
      catch (error) { reject(error); return; }
      if (!profiles.length) {
        reject(new Error('aucune activité publiée pour ce monde de simulation'));
        return;
      }

      var dialog = document.createElement('dialog');
      dialog.id = 'activityChooser';
      dialog.setAttribute('aria-labelledby', 'activityChooserTitle');
      dialog.style.maxWidth = 'min(560px, calc(100vw - 32px))';
      dialog.style.border = '1px solid #c8d2dd';
      dialog.style.borderRadius = '12px';
      dialog.style.padding = '18px';

      var title = document.createElement('h2');
      title.id = 'activityChooserTitle';
      title.textContent = 'Démarrer une activité';
      title.style.margin = '0 0 8px';
      title.style.fontSize = '19px';
      dialog.appendChild(title);

      var introduction = document.createElement('p');
      introduction.textContent = classroom ? 'Choisis une activité et son parcours. Ton programme reste inchangé.' :
        'Choisis l’activité à commencer. Ton travail devra ensuite être enregistré avec Enregistrer sous.';
      introduction.style.marginBottom = '14px';
      dialog.appendChild(introduction);

      var list = document.createElement('ul');
      list.setAttribute('role', 'list');
      list.style.display = 'grid';
      list.style.gap = '7px';
      list.style.margin = '0';
      list.style.padding = '0';
      list.style.listStyle = 'none';
      if (classroom) {
        var activityLabel = document.createElement('label');
        activityLabel.textContent = 'Activité ';
        var activitySelect = document.createElement('select');
        activitySelect.id = 'classroomActivity';
        activityLabel.appendChild(activitySelect);
        list.appendChild(activityLabel);
        var variantLabel = document.createElement('label');
        variantLabel.textContent = 'Parcours ';
        var variantSelect = document.createElement('select');
        variantSelect.id = 'classroomVariant';
        variantLabel.appendChild(variantSelect);
        list.appendChild(variantLabel);
        var selectButton = document.createElement('button');
        selectButton.type = 'button'; selectButton.textContent = 'Démarrer';
        function option(select, value, text) {
          var item = document.createElement('option');item.value=String(value);item.textContent=text;select.appendChild(item);
        }
        var activities = new Set();
        profiles.forEach(function(choice) {
          if (activities.has(choice.activity)) return;
          activities.add(choice.activity);
          option(activitySelect, choice.activity, choice.activity===0?'Vol libre':'A'+choice.activity+' — '+classroom.profile(choice).brief.title);
        });
        if (classroom.choice) activitySelect.value = String(classroom.choice.activity);
        function refresh() {
          variantSelect.replaceChildren();
          profiles.filter(c => c.activity === Number(activitySelect.value)).forEach(c => option(variantSelect,c.variant,String(c.variant)));
          if (classroom.choice && classroom.choice.activity===Number(activitySelect.value)) variantSelect.value=String(classroom.choice.variant);
          variantLabel.hidden=Number(activitySelect.value)===0;
          selectButton.disabled=!variantSelect.value;
        }
        activitySelect.addEventListener('change',refresh);refresh();
        selectButton.addEventListener('click',function(){
          var choice=profiles.find(c=>c.activity===Number(activitySelect.value)&&c.variant===Number(variantSelect.value));
          if (choice) finish(choice);
        });
        list.appendChild(selectButton);
      } else profiles.forEach(function(profile) {
        var item = document.createElement('li');
        var button = document.createElement('button');
        button.type = 'button';
        button.textContent = profile.brief && profile.brief.title ? profile.brief.title : profile.id;
        button.style.textAlign = 'left';
        button.style.width = '100%';
        button.addEventListener('click', function() { finish(profile); });
        item.appendChild(button);
        list.appendChild(item);
      });
      dialog.appendChild(list);

      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.textContent = 'Annuler';
      cancel.style.marginTop = '14px';
      cancel.addEventListener('click', function() { finish(null); });
      dialog.appendChild(cancel);

      var settled = false;
      function finish(profile) {
        if (settled) return;
        settled = true;
        if (dialog.open) dialog.close();
        dialog.remove();
        resolve(profile);
      }
      dialog.addEventListener('cancel', function(event) {
        event.preventDefault();
        finish(null);
      });

      document.body.appendChild(dialog);
      dialog.showModal();
    });
  }

  function bindProjectButtons() {
    var variantButton = document.getElementById('activityVariant');
    if (variantButton) variantButton.addEventListener('click', function() {
      operation('variant', async function() {
        // Teacher-controlled classroom variation, never program/AST metadata.
        // Keep the same .wbb ID, workspace and explicit Save/Save As target.
        var pair = switchableScenes(runtimeProfile);
        if (!pair || pair.indexOf(runtimeProfile.runtime.scene) < 0 ||
            !runtimeBackend || !runtimeBackend.capabilities ||
            runtimeBackend.capabilities.simulationScenes !== true)
          throw new Error('variante de parcours indisponible');
        var next = JSON.parse(JSON.stringify(runtimeProfile));
        next.runtime.scene = isDecisionPupilProfile(runtimeProfile) ?
          (runtimeProfile.runtime.scene === 'decision-h-a-v1' ?
            'decision-h-b-v1' : 'decision-h-a-v1') :
          (runtimeProfile.runtime.scene === 'mini-grand-prix-l-v1' ?
            'mini-grand-prix-r-v1' : 'mini-grand-prix-l-v1');
        WebeeBlocksActivityProfiles.validateProfile(next, WebeeBlocksActivities.BLOCK_CATALOG);
        await prepareProfileScene(next);
        runtimeProfile = next; // Scene only; project bytes and workspace remain intact.
        var letter = isDecisionPupilProfile(next) ?
          (next.runtime.scene === 'decision-h-b-v1' ? 'B' : 'A') :
          (next.runtime.scene === 'mini-grand-prix-r-v1' ? 'droite' : 'gauche');
        fileState('Parcours ' + letter + ' — projet .wbb inchangé', false);
        markProjectChanged('Parcours ' + letter + ' prêt');
        return next.runtime.scene;
      });
    });
    var activityButton = document.getElementById('projectActivity');
    activityButton.addEventListener('click', function() {
      return documentReplacement(activityButton, 'activity', async function() {
        var profile = await chooseActivityProfile();
        // The modal awaits a pupil decision; the session or document lock can change meanwhile.
        if (classroom) {
          if (!profile || !classroom.editorReady || !classroom.canChoose() || documentRuntimeLocked()) return null;
          var next = classroom.profile(profile);
          // Selecting the admitted context does not replace the document
          // and cannot cause an additional native LOAD.
          if (profile === classroom.choice) {
            if (classroom.requestedChoice !== profile) {
              await classroom.change(profile);
              setRuntimeStatus('PRÊT',classroomChoiceLabel(profile));
            }
            return null;
          }
          var previousWire = classroom.wire;
          var admitted = null;
          try {
            var result = await manager.changeClassroomActivity(next, async function() {
              admitted = await classroom.change(profile);
              if (!admitted) throw new Error('Choix de contexte non confirmé');
              classroom.activate(admitted);
              var transport;
              try { transport = await createDirectTransport(admitted.wire, classroomBrowserTransport); }
              catch(error) {
                diagnostic('classroom-files',error);
                transport = classroomBrowserTransport;
              }
              if (admitted.wire.transportClosed || !admitted.backend.ready)
                throw new Error('Contexte interrompu avant ouverture documentaire');
              return transport;
            });
            classroom.choice = profile;
            supported = manager.nativeFileSystemAccess;
            document.body.dataset.projectFileMode = !supported ? 'unavailable' :
              classroomBrowserTransport.nativeFileSystemAccess ? 'browser-native' : 'wwi';
            if (runtimeBackend.capabilities.simulationDebug === true) document.getElementById('debugPanel').hidden=false;
            setRuntimeStatus('PRÊT', classroomChoiceLabel(profile));
            fileState(!supported ? 'Programme conservé — accès aux fichiers indisponible.' :
              result.name && !result.retainedTarget ? 'Programme conservé — utilisez Enregistrer sous pour autoriser à nouveau le fichier.' :
              'Contexte changé — programme inchangé.', !supported);
            return result;
          } catch (error) {
            // Cancellation or explicitly refused LOAD leaves the old session
            // untouched. Any other retired/uncertain session stays disabled.
            if (classroom.wire !== previousWire || (previousWire && previousWire.transportClosed)) {
              classroom.abort();
              supported=!!classroomBrowserTransport?.nativeFileSystemAccess;
              document.body.dataset.projectFileMode=supported?'browser-native':'unavailable';
            }
            throw error;
          }
        }
        if (!profile || !supported || documentRuntimeLocked()) return null;
        var starterName = profile.id + '.wbb';
        var starterText = WebeeBlocksProjectFiles.createStarterText(profile.id);
        var result = await manager.openTemplateText(starterName, starterText);
        fileState('Activité : ' + profile.brief.title + ' — utilisez Enregistrer sous pour votre travail', false);
        markProjectChanged('Activité démarrée');
        return result;
      });
    });

    // `manager.openTemplate()` remains the explicit external-template API used
    // by compatibility/tests. The Start activity action above deliberately uses
    // embedded starter bytes so it never opens the generic OS project picker.
    var newButton = document.getElementById('projectNew');
    if (classroom && newButton) newButton.addEventListener('click', function() {
      return documentReplacement(newButton, 'new', async function() {
        var result = await manager.openTemplateText(runtimeProfile.id + '.wbb',
          WebeeBlocksProjectFiles.createStarterText(runtimeProfile.id));
        fileState('Nouveau programme — utilisez Enregistrer sous.', false);
        markProjectChanged('Nouveau programme');
        return result;
      });
    });
    var openButton = document.getElementById('projectOpen');
    openButton.addEventListener('click', function() {
      return documentReplacement(openButton, 'open', async function() {
        if (typeof manager.openIntoCurrentActivity !== 'function')
          throw new Error('Ouverture portable indisponible : vérifier la version du paquet');
        var result = await manager.openIntoCurrentActivity();
        var foreignActivity = result.sourceActivity && result.sourceActivity !== result.activity;
        // Keep the existing pupil-facing import cue in the document status,
        // never in the modern session's native/safety presentation.
        fileState((WebeeBlocksActivities.PROJECT_DOCUMENT && foreignActivity ?
          'Autre activité : vérifiez les blocs avant le vol — ' : 'Projet : ') + result.name, false);
        markProjectChanged(foreignActivity ?
          'Projet d’une autre activité ouvert : vérifiez les blocs avant le vol' : 'Projet ouvert');
      });
    });

    document.getElementById('projectSaveAs').addEventListener('click', function() {
      operation('save-as', async function() {
        var result = await manager.saveAs(suggestedName());
        fileState('Projet : ' + result.name, false);
      });
    });

    document.getElementById('projectSave').addEventListener('click', function() {
      operation('save', async function() {
        var result = await manager.save();
        fileState('Projet : ' + result.name, false);
      });
    });
  }

  window.addEventListener('webeeblocks-runtime-v2', function(event) {
    var state = event && event.detail ? event.detail.state : null;
    setRuntimeLocked(state === 'EXÉCUTION' || state === 'RÉINITIALISATION');
    if (state === 'PRÉPARATION') setRuntimeLocked(true);
  });
  // The final status event is sent while the independent native verdict is
  // still pending. Recompute the editor guard after it has fully settled.
  window.addEventListener('webeeblocks-runtime-v2-outcome-settled', renderButtons);

  window.addEventListener('load', function() {
    var phase = 'interface';
    bindDocumentRecovery();
    (async function() {
      if (!workspace || !runtimeProfile) {
        fileState('Fichiers projet indisponibles : interface non initialisée.', true);
        document.body.dataset.projectFileMode = 'unavailable';
        renderButtons();
        return;
      }

      // In the fixed-scene Grand Prix, browser-native files are purely
      // documentary. Historical scene-changing profiles and the native WWI
      // file broker still require the existing Runtime handshake.
      var initialCleanBytes = null;
      var browserTransport = null;
      if (WebeeBlocksActivities.PROJECT_DOCUMENT) {
        // Capture the initial document before waiting for a file broker.
        try { initialCleanBytes = WebeeBlocksProjectFiles.encodeProject(runtimeProfile, workspace, projectDependencies()); }
        catch (_) { /* Unknown document is not a clean baseline. */ }
        phase = 'files';
        browserTransport = WebeeBlocksProjectFiles.createBrowserTransport(window, document);
      }
      var directRobotWindow = null;
      if (!classroom && (!browserTransport || !browserTransport.nativeFileSystemAccess)) {
        phase = 'simulation';
        directRobotWindow = await waitForSimulationReady();
      }
      phase = 'files';
      classroomBrowserTransport = classroom ? browserTransport : null;
      var admitted=null, bootRefused=false;
      if(classroom) {
        try {
          admitted=await classroom.bootPromise;
          if(admitted) {
            classroom.choice=admitted.choice;
            applyProfile(classroom.profile(admitted.choice));
            classroom.activate(admitted);
            directRobotWindow=admitted.wire;
          }
        } catch(error) {
          bootRefused=error?.code==='DOCUMENT_IN_USE';
          diagnostic('classroom-recovery',error);
        }
      }
      // A locally authenticated tab may edit its own first document even
      // when native admission fails. A foreign/refused new tab has no such
      // authority; a genuine existing draft remains recoverable even when
      // its native flight ownership cannot be recovered.
      var rawDraft=classroom && classroom.recoveryKey ?
        window.sessionStorage.getItem(classroom.storageKey+'-draft') : null;
      var documentAvailable=!!(classroom && classroom.recoveryKey &&
        (admitted || rawDraft!==null || !bootRefused));
      var transport;
      var deferBroker = classroom && admitted?.identity.kind === 'RESET_REQUIRED' &&
        !browserTransport?.nativeFileSystemAccess;
      if(classroom && !directRobotWindow) {
        transport=documentAvailable ? browserTransport : {nativeFileSystemAccess:false,mode:'awaiting-activity'};
      } else {
        try {transport=await createDirectTransport(directRobotWindow,browserTransport,deferBroker);}
        catch(error) {if(!classroom)throw error;diagnostic('classroom-files',error);transport=browserTransport;}
      }
      if (!classroom && brokerTransport && directRobotWindow.transportClosed)
        throw new Error('Webots session ended during file discovery');
      phase = 'manager';

      manager = WebeeBlocksProjectFiles.createManager(Object.assign(projectDependencies(), {
        workspace: workspace,
        getProfile: function() { return runtimeProfile; },
        setProfile: applyProfile,
        preserveDocumentProfile: !!classroom,
        // The singleton Grand Prix profile is selected by the host; a
        // document/template can never cause a native scene transaction.
        prepareProfile: WebeeBlocksActivities.PROJECT_DOCUMENT ? undefined : prepareProfileScene,
        initialCleanBytes: initialCleanBytes,
        confirmDiscard: WebeeBlocksActivities.PROJECT_DOCUMENT ? function() {
          return typeof window.confirm === 'function' && window.confirm(
            'Le projet contient des modifications non enregistrées. Continuer sans les enregistrer ?');
        } : undefined,
        transport: transport
      }));
      window.WebeeBlocksProjectManager = manager;
      var recovered=false;
      if(documentAvailable) {
        // The first authenticated document needs its ordinary editing toolbox
        // even if native admission failed. Only activation publishes a course.
        if(!admitted && rawDraft===null)workspace.updateToolbox(buildToolbox(runtimeProfile));
        if(rawDraft!==null) {
          // Qt references survive ONLY proven rotation of the same native
          // broker. A new process or unavailable broker can never inherit them.
          var draft=JSON.parse(rawDraft);
          manager.restoreSessionDraft(draft,admitted?runtimeProfile:null,
            !!(admitted && admitted.wire.documentSession?.recovered() && transport===brokerTransport),
            classroom.storageKey+'-target');
          recovered=true;
        }
        classroom.editorReady=true;
        draftEnabled=true;
        workspace.addChangeListener(event=>{if(event && !event.isUiEvent)persistDraft();});
        window.addEventListener('pagehide',persistDraft);
        // Browser-native protection for ordinary tab/window closure. Browsers
        // also apply it to reload/navigation and require user activation.
        // Do not save, change the baseline or serialize on every editor event.
        window.addEventListener('beforeunload', function(event) {
          if (!classroom.editorReady || !manager.isDirty()) return;
          event.preventDefault();
          event.returnValue = '';
        });
        persistDraft();
      }
      var pendingBroker = deferBroker && transport === brokerTransport && !transport.capabilities;
      supported = manager.nativeFileSystemAccess && !pendingBroker;
      document.body.dataset.projectFileMode = supported ? (classroom && transport===brokerTransport ? 'wwi' : transport===browserTransport ? 'browser-native' : transport.mode || 'native') : (classroom && !documentAvailable ? 'awaiting-activity' : 'unavailable');
      window.dispatchEvent(new CustomEvent('webeeblocks-project-files-ready', {
        detail: {nativeFileSystemAccess: supported, mode: document.body.dataset.projectFileMode}
      }));

      if (!supported && !classroom) {
        fileState('Aucun accès aux fichiers projet utilisable. Prévenez votre enseignant.', true);
        renderButtons();
        return;
      }

      if(classroom && admitted && !admitted.wire.transportClosed) {
        if(runtimeBackend.capabilities.simulationDebug===true)document.getElementById('debugPanel').hidden=false;
        var resetRequired=admitted.identity?.kind==='RESET_REQUIRED';
        var contextLabel=classroom.requestedChoice!==admitted.choice ?
          'Contexte demandé non confirmé : '+classroomChoiceLabel(classroom.requestedChoice)+
            '. Contexte disponible : '+classroomChoiceLabel(admitted.choice) :
          classroomChoiceLabel(admitted.choice);
        setRuntimeStatus(resetRequired?'TERMINÉ':'PRÊT', contextLabel+
          (resetRequired?' — réinitialisez la simulation avant de relancer.':''));
      }
      fileState(recovered ? (manager.currentName()?'Programme récupéré : '+manager.currentName():'Programme récupéré') :
        classroom && !admitted ? (documentAvailable ? 'Simulation indisponible. Vous pouvez travailler sur votre programme.' :
          'Session non disponible. Prévenez votre enseignant.') :
        'Aucun fichier projet sélectionné', false);
      bindProjectButtons();
      renderButtons();
      if (pendingBroker) discoverRecoveredBroker(transport, directRobotWindow);
    })().catch(function(error) {
      diagnostic('initialisation-' + phase, error);
      if(classroom && classroom.wire && classroom.choice)classroom.abort();
      // A transport/READY failure is not a browser capability observation.
      // Keep every project action disabled; do not retry an uncertain start.
      supported = false;
      document.body.dataset.projectFileMode = 'unavailable';
      var message = phase === 'simulation' ?
        'Fichiers projet indisponibles : connexion à la simulation non établie.' :
        phase === 'files' ?
          'Initialisation de l’accès aux fichiers projet impossible (navigateur ou service local).' :
          'Initialisation de l’interface des fichiers projet impossible.';
      fileState(message + ' Prévenez votre enseignant.', true);
      renderButtons();
    });
  });
})();
