(function(root, factory) {
  if (typeof module === 'object' && module.exports)
    module.exports = factory();
  else
    root.WebeeBlocksWwiBackend = factory();
})(typeof self !== 'undefined' ? self : this, function() {
  'use strict';

  var PREFIX = 'WEBEEBLOCKS_RUNTIME_V2';
  var MISSION_EVALUATION_TYPE = 'mission-state-v1';
  var OUTCOME_STATES = Object.freeze({achieved:true, 'not-achieved':true, interrupted:true});
  var ORACLE_TOKEN = /^[A-Za-z0-9_.-]{1,63}$/;

  function RuntimeV2BackendError(code) {
    this.name = 'RuntimeV2BackendError';
    this.code = String(code);
    this.message = 'Runtime v2 backend error: ' + this.code;
    if (Error.captureStackTrace)
      Error.captureStackTrace(this, RuntimeV2BackendError);
  }
  RuntimeV2BackendError.prototype = Object.create(Error.prototype);
  RuntimeV2BackendError.prototype.constructor = RuntimeV2BackendError;

  function RuntimeV2WwiBackend(robotWindow, options) {
    if (!robotWindow || typeof robotWindow.send !== 'function')
      throw new Error('Runtime v2 RobotWindow transport unavailable');
    this.robotWindow = robotWindow;
    this.timeoutMs = options && Number.isFinite(options.timeoutMs) ? options.timeoutMs : 35000;
    // Strict opt-in only for the Grand Prix Route simulation: one native
    // TAKEOFF took 52.319 s wall time in real R2025a while its reply was
    // still in flight. Keep ADMISSION, STOP, RESET, LAND, mission outcome,
    // all other commands and the physical backend at the existing budget.
    // Never retry an ambiguously timed-out effect.
    this.routeTakeoffTimeoutMs = options && options.simulationAdmission === true &&
      options.routeTakeoffTimeoutMs === 90000 ? 90000 : null;
    // World evaluators settle in simulation time. A separate 2 s wall budget
    // incorrectly rejected valid negative results on a slower classroom PC.
    // Keep the same bounded observation budget as other backend operations;
    // only a real exact-attempt/oracle terminal response can supply the result.
    this.outcomeSettleMs = options && Number.isFinite(options.outcomeSettleMs) ? options.outcomeSettleMs : this.timeoutMs;
    this.outcomePollMs = options && Number.isFinite(options.outcomePollMs) ? options.outcomePollMs : 50;
    this.nextId = 1;
    this.timeObservationEpoch = 0;
    this.pending = Object.create(null);
    this.ready = false;
    this.readyWaiters = [];
    this.connectedOnce = false;
    this.simulationStopped = false;
    this.completedMissionOracle = null;
    this.failureProbeMissionOracle = null;
    // READY proves liveness, not which scene the surviving controller selected.
    this.sceneIdentity = null;
    this.scenePreparationPending = false;
    var capabilities = {
      conditionalLoops: true,
      procedures: true,
      elapsedSimulationTime: true,
      actions: ['takeoff', 'move', 'vertical', 'turn', 'wait', 'set_speed', 'set_light', 'land'],
      rangeDirections: ['front', 'back', 'left', 'right', 'up'],
      moveDirections: ['forward', 'back', 'left', 'right'],
      verticalDirections: ['up', 'down']
    };
    if (options && options.simulationDebug === true)
      capabilities.simulationDebug = true;
    if (options && options.simulationReset === true)
      capabilities.simulationReset = true;
    if (options && options.simulationStop === true)
      capabilities.simulationStop = true;
    if (options && options.simulationScenes === true)
      capabilities.simulationScenes = true;
    if (options && options.simulationAdmission === true)
      capabilities.simulationAdmission = true;
    this.capabilities = Object.freeze(capabilities);
    var self = this;
    if (typeof robotWindow.addCloseListener === 'function')
      robotWindow.addCloseListener(function() { self._transportClosed(); });
  }

  RuntimeV2WwiBackend.prototype._transportClosed = function() {
    this.ready = false;
    this.timeObservationEpoch += 1;
    this.sceneIdentity = null;
    this.readyWaiters.splice(0).forEach(function(waiter) {
      clearTimeout(waiter.timer);
      waiter.reject(new RuntimeV2BackendError('TRANSPORT_CLOSED'));
    });
    this._cancelPending('TRANSPORT_CLOSED');
  };

  RuntimeV2WwiBackend.prototype.waitUntilReady = function() {
    if (this.robotWindow.transportClosed) return Promise.reject(new RuntimeV2BackendError('TRANSPORT_CLOSED'));
    if (this.ready)
      return Promise.resolve();
    var self = this;
    return new Promise(function(resolve, reject) {
      var firstWaiter = self.readyWaiters.length === 0;
      var waiter = {resolve: resolve, reject: reject, timer: null};
      waiter.timer = setTimeout(function() {
        var index = self.readyWaiters.indexOf(waiter);
        if (index !== -1)
          self.readyWaiters.splice(index, 1);
        reject(new Error('Runtime v2 READY timeout'));
      }, self.timeoutMs);
      self.readyWaiters.push(waiter);
      if (!firstWaiter)
        return;
      try {
        // READY is normally emitted spontaneously by the controller. The explicit
        // HELLO makes late/early Robot Window attachment deterministic without
        // changing any student-visible action or replaying a program.
        self.robotWindow.send(PREFIX + ' HELLO');
      } catch (error) {
        clearTimeout(waiter.timer);
        var index = self.readyWaiters.indexOf(waiter);
        if (index !== -1)
          self.readyWaiters.splice(index, 1);
        reject(error);
      }
    });
  };

  RuntimeV2WwiBackend.prototype._request = function(parts, waitMs) {
    if (this.robotWindow.transportClosed) return Promise.reject(new RuntimeV2BackendError('TRANSPORT_CLOSED'));
    var self = this;
    var sceneNonce = null;
    if (parts[0] === 'SCENE') {
      // Numeric request IDs restart at each Robot Window. A fresh correlation
      // token must survive routing an old connection's ACK to this receiver.
      var bytes = new Uint8Array(32);
      if (!globalThis.crypto || typeof globalThis.crypto.getRandomValues !== 'function')
        return Promise.reject(new Error('Runtime v2 scene correlation unavailable'));
      globalThis.crypto.getRandomValues(bytes);
      sceneNonce = Array.from(bytes, function(b) { return b.toString(16).padStart(2, '0'); }).join('');
      parts = parts.concat([sceneNonce]);
    }
    var requestTimeout = parts[0] === 'TAKEOFF' && this.routeTakeoffTimeoutMs !== null
      ? this.routeTakeoffTimeoutMs : this.timeoutMs;
    if (waitMs !== undefined) {
      if (!Number.isFinite(waitMs) || waitMs <= 0)
        return Promise.reject(new RuntimeV2BackendError('ADMISSION_UNAVAILABLE'));
      requestTimeout = Math.min(requestTimeout, waitMs);
    }
    // Simulation program requests must have a response of the expected kind.
    var flightReply = null;
    if (this.capabilities.simulationStop === true && this.capabilities.simulationReset === true) {
      if (/^(TAKEOFF|MOVE|VERTICAL|TURN|WAIT|SPEED|LIGHT|LAND)$/.test(parts[0])) flightReply = 'OK';
      if (/^(RANGE|ELAPSED)$/.test(parts[0])) flightReply = 'VALUE';
    }
    var id = this.nextId++;
    return new Promise(function(resolve, reject) {
      var timer = setTimeout(function() {
        if (!self.pending[id]) return;
        delete self.pending[id];
        var error = new Error('Runtime v2 request timeout id=' + id + ' command=' + parts[0]);
        // A lost reply to a flight-program command is not a native refusal.
        // Reuse the simulation recovery STOP path; do not retry the command.
        if (flightReply)
          error.code = 'FLIGHT_REQUEST_TIMEOUT';
        reject(error);
      }, requestTimeout);
      self.pending[id] = {resolve: resolve, reject: reject, timer: timer, sceneNonce: sceneNonce,
        admission: parts[0] === 'ADMISSION', flightReply: flightReply, flightCommand: parts[0],
        recoveryAckOnly: parts[0] === 'STOP' || parts[0] === 'RESET'};
      try {
        self.robotWindow.send(PREFIX + ' REQUEST ' + id + ' ' + parts.join(' '));
      } catch (error) {
        clearTimeout(timer);
        delete self.pending[id];
        // A transport exception cannot attest whether the effect reached native code.
        if (flightReply) {
          var unconfirmed = new RuntimeV2BackendError('FLIGHT_REQUEST_UNCONFIRMED');
          unconfirmed.cause = error;
          reject(unconfirmed);
        } else reject(error);
      }
    });
  };

  RuntimeV2WwiBackend.prototype._cancelAdmissionRequests = function(code) {
    var self = this;
    Object.keys(this.pending).forEach(function(id) {
      var request = self.pending[id];
      if (!request.admission) return;
      delete self.pending[id];
      clearTimeout(request.timer);
      request.reject(new RuntimeV2BackendError(code));
    });
  };

  RuntimeV2WwiBackend.prototype._cancelPending = function(code) {
    var pending = this.pending;
    this.pending = Object.create(null);
    Object.keys(pending).forEach(function(id) {
      clearTimeout(pending[id].timer);
      pending[id].reject(new RuntimeV2BackendError(code));
    });
  };

  RuntimeV2WwiBackend.prototype.handleMessage = function(message) {
    if (typeof message !== 'string' || message.indexOf(PREFIX + ' ') !== 0)
      return false;
    if (this.robotWindow.transportClosed) return true;
    var startupReady = message === PREFIX + ' READY';
    var helloReady = message === PREFIX + ' READY HELLO';
    if (startupReady || helloReady) {
      // A delayed HELLO reply may follow startup READY and even a scene ACK.
      // It only releases an outstanding liveness wait; it cannot revoke or
      // recreate evidence on an already-ready backend or after a cancelled wait.
      if (helloReady && (this.ready || this.readyWaiters.length === 0))
        return true;
      // Bare READY is one-shot per controller. A new process sharing a live
      // socket cannot confirm the previous one's RESET, STOP, files or verdict.
      if (startupReady && this.connectedOnce && this.robotWindow.preserveDocument) {
        this.robotWindow.endSession();
        return true;
      }
      this.connectedOnce = true;
      // The native process may have restarted without reloading its world.
      // No scene identity survives that liveness message as positive evidence.
      if (startupReady) {
        this.timeObservationEpoch += 1;
        this._cancelAdmissionRequests('RESET_CANCELLED');
        if (this.ready) this._cancelPending('RESET_CANCELLED');
        this.sceneIdentity = null;
      }
      this.ready = true;
      var waiters = this.readyWaiters.splice(0);
      waiters.forEach(function(waiter) {
        clearTimeout(waiter.timer);
        waiter.resolve();
      });
      return true;
    }
    var sceneAck = message.match(/^WEBEEBLOCKS_RUNTIME_V2 RESPONSE (\d+) SCENE_OK ([0-9a-f]{64})$/);
    if (sceneAck) {
      var scenePending = this.pending[Number(sceneAck[1])];
      if (scenePending && scenePending.sceneNonce === sceneAck[2]) {
        clearTimeout(scenePending.timer);
        delete this.pending[Number(sceneAck[1])];
        scenePending.resolve(null);
      }
      return true;
    }
    var match = message.match(/^WEBEEBLOCKS_RUNTIME_V2 RESPONSE (\d+) (OK|VALUE ([^\s]+)|STATE ([A-Za-z-]+)(?: reason=([a-z][a-z-]{0,31}))?|ERR ([A-Z0-9_]+))$/);
    if (!match)
      return true;
    var id = Number(match[1]);
    var pending = this.pending[id];
    if (!pending)
      return true;
    if (pending.sceneNonce && match[2] === 'OK')
      return true; // A legacy/other connection's ACK cannot confirm this scene.
    clearTimeout(pending.timer);
    delete this.pending[id];
    // Recovery must be confirmed by an explicit native OK, not a sensor
    // value or mission state carrying the same numerical request ID.
    if (pending.recoveryAckOnly && match[2] !== 'OK' && match[6] === undefined) {
      pending.reject(new RuntimeV2BackendError('INVALID_RESPONSE'));
    } else if (pending.flightReply && match[6] === undefined &&
        (pending.flightReply === 'OK' ? match[2] !== 'OK' :
          match[3] === undefined || !Number.isFinite(Number(match[3])) ||
          (pending.flightCommand === 'ELAPSED' && Number(match[3]) < 0) ||
          // Native RANGE rejects samples outside [0, 2.001] metres.
          (pending.flightCommand === 'RANGE' && (Number(match[3]) < 0 || Number(match[3]) > 2.001)))) {
      var invalidFlightReply = new RuntimeV2BackendError('FLIGHT_REQUEST_UNCONFIRMED');
      // Keep the established elapsed-time diagnostic alongside the recovery code.
      if (pending.flightCommand === 'ELAPSED')
        invalidFlightReply.message = 'Runtime v2 invalid elapsed time response';
      pending.reject(invalidFlightReply);
    } else if (match[2] === 'OK') {
      pending.resolve(null);
    } else if (match[3] !== undefined) {
      var value = Number(match[3]);
      if (!Number.isFinite(value))
        pending.reject(new Error('Runtime v2 invalid numeric response id=' + id));
      else
        pending.resolve(value);
    } else if (match[4] !== undefined) {
      if (!Object.prototype.hasOwnProperty.call(OUTCOME_STATES, match[4]) ||
          (match[5] && match[4] !== 'not-achieved'))
        pending.reject(new Error('Runtime v2 invalid activity outcome state id=' + id));
      else
        pending.resolve(match[5] ? {status:match[4], reason:match[5]} : match[4]);
    } else {
      pending.reject(new RuntimeV2BackendError(match[6]));
    }
    return true;
  };

  RuntimeV2WwiBackend.prototype._guardSimulationStopped = function() {
    if (this.robotWindow.transportClosed) return Promise.reject(new RuntimeV2BackendError('TRANSPORT_CLOSED'));
    return this.simulationStopped ? Promise.reject(new RuntimeV2BackendError('USER_STOPPED')) : null;
  };

  RuntimeV2WwiBackend.prototype._missionOracle = function(evaluation) {
    if (!evaluation || evaluation.type !== MISSION_EVALUATION_TYPE)
      throw new Error('Runtime v2 unsupported activity outcome evaluation');
    var oracle = evaluation.oracle;
    if (typeof oracle !== 'string' || !ORACLE_TOKEN.test(oracle))
      throw new Error('Runtime v2 invalid activity outcome oracle');
    return oracle;
  };

  RuntimeV2WwiBackend.prototype._waitForAdmission = function(epoch) {
    var self = this, previous = -Infinity;
    function clock() {
      if (typeof performance === 'undefined' || typeof performance.now !== 'function')
        throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
      var now = performance.now();
      if (!Number.isFinite(now) || now < previous)
        throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
      previous = now;
      return now;
    }
    function current() {
      if (self.simulationStopped) throw new RuntimeV2BackendError('USER_STOPPED');
      if (self.timeObservationEpoch !== epoch) throw new RuntimeV2BackendError('RESET_CANCELLED');
      if (!self.ready) throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
    }
    var deadline;
    try {
      current();
      if (!Number.isFinite(this.timeoutMs) || this.timeoutMs <= 0)
        throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
      deadline = clock() + this.timeoutMs;
    } catch (error) { return Promise.reject(error); }
    function poll() {
      current();
      var remaining = deadline - clock();
      if (remaining <= 0) throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
      return self._request(['ADMISSION'], remaining).then(function(value) {
        current();
        var left = deadline - clock();
        if (left <= 0) throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
        if (value === 1) return;
        if (value !== 0) throw new RuntimeV2BackendError('ADMISSION_UNAVAILABLE');
        return new Promise(function(resolve) {
          setTimeout(resolve, Math.min(50, left));
        }).then(poll);
      });
    }
    return Promise.resolve().then(poll);
  };

  RuntimeV2WwiBackend.prototype.takeoff = function(heightM) {
    this.timeObservationEpoch += 1;
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    var parts = ['TAKEOFF', Number(heightM).toPrecision(17)];
    if (!this.capabilities.simulationAdmission) return this._request(parts);
    var self = this, epoch = this.timeObservationEpoch;
    return this._waitForAdmission(epoch).then(function() {
      // A positive peek never authorizes an effect after STOP/RESET/restart.
      if (self.simulationStopped) throw new RuntimeV2BackendError('USER_STOPPED');
      if (self.timeObservationEpoch !== epoch) throw new RuntimeV2BackendError('RESET_CANCELLED');
      return self._request(parts); // Exactly once; the native guard rechecks READY.
    });
  };
  RuntimeV2WwiBackend.prototype.prepareActivity = function(profile) {
    if (!this.capabilities.simulationScenes)
      return Promise.reject(new Error('Runtime v2 simulation scenes unavailable'));
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    if (this.scenePreparationPending)
      return Promise.reject(new RuntimeV2BackendError('SCENE_BUSY'));
    // A profile declares its scene; an unknown activity must never silently
    // fall back to the obstacle-filled legacy scene.
    var scene = profile && profile.runtime && profile.runtime.scene;
    // Explicitly staged school scene tokens, never inferred from activity IDs.
    // Native scene admission remains authoritative: the physical runtime
    // refuses altitude/orientation; only the school selector may ACK them.
    if (scene !== 'sequence-v1' && scene !== 'legacy-v1' &&
        scene !== 'altitude-v1' && scene !== 'orientation-v1' &&
        scene !== 'decision-h-a-v1' && scene !== 'decision-h-b-v1' &&
        scene !== 'mini-grand-prix-l-v1' && scene !== 'mini-grand-prix-r-v1')
      return Promise.reject(new RuntimeV2BackendError('SCENE_UNAVAILABLE'));
    if (this.sceneIdentity === scene) return Promise.resolve();
    this.sceneIdentity = null; // An unknown import outcome must be reconstructed.
    this.scenePreparationPending = true;
    var self = this, epoch = this.timeObservationEpoch;
    return this._request(['SCENE', scene]).then(function(value) {
      if (epoch !== self.timeObservationEpoch)
        throw new RuntimeV2BackendError('RESET_CANCELLED');
      if (value !== null) throw new Error('Runtime v2 invalid scene acknowledgement');
      self.sceneIdentity = scene;
      return value;
    }).finally(function() { self.scenePreparationPending = false; });
  };
  RuntimeV2WwiBackend.prototype.move = function(direction, distanceM) { return this._guardSimulationStopped() || this._request(['MOVE', String(direction), Number(distanceM).toPrecision(17)]); };
  RuntimeV2WwiBackend.prototype.vertical = function(direction, distanceM) { return this._guardSimulationStopped() || this._request(['VERTICAL', String(direction), Number(distanceM).toPrecision(17)]); };
  RuntimeV2WwiBackend.prototype.turn = function(angleDeg) { return this._guardSimulationStopped() || this._request(['TURN', Number(angleDeg).toPrecision(17)]); };
  RuntimeV2WwiBackend.prototype.wait = function(seconds) { return this._guardSimulationStopped() || this._request(['WAIT', Number(seconds).toPrecision(17)]); };
  RuntimeV2WwiBackend.prototype.setSpeed = function(speedMps) { return this._guardSimulationStopped() || this._request(['SPEED', Number(speedMps).toPrecision(17)]); };
  RuntimeV2WwiBackend.prototype.setLight = function(color) { return this._guardSimulationStopped() || this._request(['LIGHT', String(color)]); };
  RuntimeV2WwiBackend.prototype.land = function() { this.timeObservationEpoch += 1; return this._guardSimulationStopped() || this._request(['LAND']); };
  RuntimeV2WwiBackend.prototype.readElapsedTime = function() {
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    var self = this, epoch = this.timeObservationEpoch;
    return this._request(['ELAPSED']).then(function(value) {
      if (epoch !== self.timeObservationEpoch) throw new RuntimeV2BackendError('TIME_UNAVAILABLE');
      if (typeof value !== 'number' || !Number.isFinite(value) || value < 0)
        throw new Error('Runtime v2 invalid elapsed time response');
      return value;
    });
  };
  RuntimeV2WwiBackend.prototype.readRange = function(direction) { return this._guardSimulationStopped() || this._request(['RANGE', String(direction)]); };
  RuntimeV2WwiBackend.prototype.completeActivityMission = function(evaluation) {
    var oracle;
    try { oracle = this._missionOracle(evaluation); }
    catch (error) { return Promise.reject(error); }
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    var self = this;
    return this._request(['COMPLETE', oracle]).then(function(value) {
      self.completedMissionOracle = oracle;
      self.failureProbeMissionOracle = null;
      return value;
    });
  };
  RuntimeV2WwiBackend.prototype.probeActivityMissionFailure = function(evaluation) {
    var oracle;
    try { oracle = this._missionOracle(evaluation); }
    catch (error) { return Promise.reject(error); }
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    var self = this;
    return this._request(['FAILURE', oracle]).then(function(value) {
      self.failureProbeMissionOracle = oracle;
      return value;
    });
  };
  RuntimeV2WwiBackend.prototype.readActivityOutcome = function(evaluation) {
    var oracle;
    try { oracle = this._missionOracle(evaluation); }
    catch (error) { return Promise.reject(error); }
    var stopped = this._guardSimulationStopped();
    if (stopped) return stopped;
    var self = this;
    function requestOnce() {
      return self._request(['OUTCOME', oracle]).then(function(raw) {
        var status = typeof raw === 'string' ? raw : raw && raw.status;
        if (!Object.prototype.hasOwnProperty.call(OUTCOME_STATES, status))
          throw new Error('Runtime v2 invalid activity outcome state');
        return raw && raw.reason ? {status:status, reason:raw.reason} : {status:status};
      });
    }
    if (this.completedMissionOracle !== oracle && this.failureProbeMissionOracle !== oracle)
      return requestOnce();
    var deadline = Date.now() + Math.max(0, this.outcomeSettleMs);
    function poll() {
      return requestOnce().catch(function(error) {
        if (!(error && error.code === 'OUTCOME_UNAVAILABLE') || Date.now() >= deadline)
          throw error;
        return new Promise(function(resolve) {
          setTimeout(resolve, Math.max(0, self.outcomePollMs));
        }).then(poll);
      });
    }
    return poll();
  };
  RuntimeV2WwiBackend.prototype.stopSimulation = function() {
    if (!this.capabilities || this.capabilities.simulationStop !== true)
      return Promise.reject(new Error('Runtime v2 simulation stop unavailable'));
    this.timeObservationEpoch += 1;
    this.simulationStopped = true;
    this._cancelAdmissionRequests('USER_STOPPED');
    this.sceneIdentity = null;
    return this._request(['STOP']);
  };
  RuntimeV2WwiBackend.prototype.resetSimulation = function() {
    if (!this.capabilities || this.capabilities.simulationReset !== true)
      return Promise.reject(new Error('Runtime v2 simulation reset unavailable'));
    this.timeObservationEpoch += 1;
    this.sceneIdentity = null;
    this._cancelPending('RESET_CANCELLED');
    this.completedMissionOracle = null;
    this.failureProbeMissionOracle = null;
    this.ready = false;
    var self = this;
    return this._request(['RESET']).then(function(value) {
      if (self.robotWindow.transportClosed) throw new RuntimeV2BackendError('TRANSPORT_CLOSED');
      self.ready = true;
      self.simulationStopped = false;
      return value;
    }, function(error) {
      if (!self.robotWindow.transportClosed) self.ready = true;
      throw error;
    });
  };


  // DISCOVER does not grant authority. The native process supplies an
  // independent challenge before a document may claim it. Only a real
  // tagged Runtime HELLO reply completes readiness, never an admission ACK.
  RuntimeV2WwiBackend.createDocumentSession = function(recoveryKey, recovering) {
    if (recoveryKey !== undefined && !/^[0-9a-f]{64}$/.test(recoveryKey))
      throw new RuntimeV2BackendError('DOCUMENT_SESSION_UNAVAILABLE');
    if (!globalThis.crypto || typeof globalThis.crypto.getRandomValues !== 'function')
      throw new RuntimeV2BackendError('DOCUMENT_SESSION_UNAVAILABLE');
    var bytes = new Uint8Array(32);
    globalThis.crypto.getRandomValues(bytes);
    var token = Array.from(bytes, function(b) { return b.toString(16).padStart(2, '0'); }).join('');
    var prefix = 'WEBEEBLOCKS_DOCUMENT_V1 ';
    var epoch = null;
    var state = 'new';
    var retiredEpoch = null;
    var hello = PREFIX + ' HELLO';
    function fail(code) {
      state = 'closed';
      throw new RuntimeV2BackendError(code);
    }
    return {
      encode: function(message) {
        if (state === 'closed') throw new RuntimeV2BackendError('TRANSPORT_CLOSED');
        if (message === 'init robot window') return message;
        if (state === 'new' && message === hello) {
          state = 'discovering';
          return prefix + 'DISCOVER ' + token;
        }
        if ((state === 'discovering' || state === 'claiming') && message === hello) return null;
        if (state !== 'active') throw new RuntimeV2BackendError('DOCUMENT_SESSION_UNAVAILABLE');
        return prefix + 'DATA ' + epoch + ' ' + token + ' ' + message;
      },
      decode: function(message, sendWire) {
        if (state === 'closed' || typeof message !== 'string') return null;
        if (message === PREFIX + ' READY') {
          if (epoch !== null) fail('TRANSPORT_CLOSED');
          // The first discovery may have preceded the native receive loop.
          // Re-discover only on the real startup marker, before any claim.
          if (state === 'discovering') sendWire(prefix + 'DISCOVER ' + token);
          return null;
        }
        var match = /^WEBEEBLOCKS_DOCUMENT_V1 (CHALLENGE|REFUSED|DATA) ([0-9a-f]{32}) ([0-9a-f]{64})(?: (.+))?$/.exec(message);
        if (!match || match[3] !== token || (match[1] === 'DATA') !== (match[4] !== undefined)) return null;
        if (match[1] === 'CHALLENGE' && state === 'discovering') {
          if (retiredEpoch === match[2]) fail('DOCUMENT_IN_USE');
          epoch = match[2];
          state = 'claiming';
          sendWire(prefix + 'CLAIM ' + epoch + ' ' + token + (recoveryKey ? ' ' + recoveryKey : ''));
          return null;
        }
        if (match[1] === 'REFUSED' && state === 'discovering' && recovering && recoveryKey && retiredEpoch === null) {
          retiredEpoch = match[2];
          sendWire(prefix + 'RECOVER ' + retiredEpoch + ' ' + recoveryKey + ' ' + token);
          sendWire(prefix + 'DISCOVER ' + token);
          return null;
        }
        if (match[1] === 'REFUSED' && (state === 'discovering' || epoch === match[2]))
          fail('DOCUMENT_IN_USE');
        if (match[1] !== 'DATA' || epoch !== match[2]) return null;
        if (state === 'claiming' && match[4] === PREFIX + ' READY HELLO') state = 'active';
        return state === 'active' ? match[4] : null;
      },
      recovered: function() { return state === 'active' && retiredEpoch !== null; },
      close: function() { state = 'closed'; }
    };
  };

  RuntimeV2WwiBackend.BackendError = RuntimeV2BackendError;
  return RuntimeV2WwiBackend;
});
