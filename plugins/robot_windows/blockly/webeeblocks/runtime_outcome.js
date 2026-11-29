(function(root, factory) {
  if (typeof module === 'object' && module.exports)
    module.exports = factory();
  else
    root.WebeeBlocksRuntimeOutcome = factory();
})(typeof self !== 'undefined' ? self : this, function() {
  'use strict';

  var MISSION_EVALUATION_TYPE = 'mission-state-v1';
  var MISSION_STATES = Object.freeze({
    achieved: Object.freeze({state: 'MISSION RÉUSSIE', detail: 'Mission accomplie'}),
    'not-achieved': Object.freeze({state: 'MISSION NON RÉUSSIE', detail: 'Mission non accomplie'}),
    interrupted: Object.freeze({state: 'MISSION INTERROMPUE', detail: 'Mission interrompue'})
  });

  function isRetryable(error) {
    return !!(error && error.code === 'PROGRAM_INVALID');
  }

  function requiresSafeStop(error) {
    return isRetryable(error) || !!(error &&
      (error.code === 'EXECUTION_BUDGET_LIMIT' || error.code === 'LOOP_ITERATION_LIMIT' ||
       error.code === 'FLIGHT_REQUEST_TIMEOUT' || error.code === 'FLIGHT_REQUEST_UNCONFIRMED'));
  }

  // These are technical observations/refusals, not a diagnosis of the
  // pupil's algorithm or proof of a completed physical action.
  var TECHNICAL_GUIDANCE = Object.freeze({
    ADMISSION_UNAVAILABLE: 'Le départ n’a pas pu être autorisé. Prévenez votre enseignant avant de relancer.',
    SCENE_UNAVAILABLE: 'La scène demandée n’est pas disponible. Prévenez votre enseignant.',
    SCENE_BUSY: 'Le changement de scène n’a pas pu être effectué. Prévenez votre enseignant.',
    TIME_UNAVAILABLE: 'Le temps de simulation n’a pas pu être confirmé. Prévenez votre enseignant avant de relancer.',
    OUTCOME_UNAVAILABLE: 'Le résultat de la mission n’a pas pu être confirmé. Prévenez votre enseignant.',
    OUTCOME_MISMATCH: 'Le résultat reçu ne correspond pas à la mission attendue. Prévenez votre enseignant.',
    TIME_LIMIT: 'L’exécution a été interrompue sans résultat de mission confirmé. Prévenez votre enseignant avant de relancer.'
  });

  function classify(error) {
    var machineCode = error && typeof error.code === 'string' ? error.code : null;
    if (machineCode === 'PROGRAM_INVALID') {
      return {
        state: 'À CORRIGER',
        detail: error && typeof error.studentDetail === 'string' && error.studentDetail ? error.studentDetail : 'Le programme doit être corrigé avant de lancer.',
        machineCode: machineCode
      };
    }
    if (machineCode === 'EXECUTION_BUDGET_LIMIT') {
      return {
        state: 'ARRÊTÉ',
        detail: 'Le programme a atteint sa limite d’étapes. Simplifiez les boucles ou réduisez les répétitions. Réinitialisez la simulation avant de relancer.',
        machineCode: machineCode
      };
    }
    if (machineCode === 'LOOP_ITERATION_LIMIT') {
      return {
        state: 'ARRÊTÉ',
        detail: error && typeof error.studentDetail === 'string' && error.studentDetail ?
          error.studentDetail : 'Limite de boucle atteinte. Réinitialisez la simulation avant de relancer.',
        machineCode: machineCode
      };
    }
    if (machineCode === 'USER_STOPPED') {
      return {
        state: 'ARRÊTÉ',
        detail: 'Vol arrêté — réinitialisez la simulation avant de relancer',
        machineCode: machineCode
      };
    }
    if (machineCode === 'UNSAFE_OR_TIMEOUT') {
      return {
        state: 'ARRÊTÉ',
        detail: 'L’action n’a pas pu être terminée',
        machineCode: machineCode
      };
    }
    return {
      state: 'ERREUR',
      detail: Object.prototype.hasOwnProperty.call(TECHNICAL_GUIDANCE, machineCode) ?
        TECHNICAL_GUIDANCE[machineCode] : 'Une erreur technique a interrompu l’exécution. Prévenez votre enseignant avant de relancer.',
      machineCode: machineCode
    };
  }

  function supportsMissionEvaluation(evaluation) {
    return !!(evaluation && evaluation.type === MISSION_EVALUATION_TYPE);
  }

  var GRAND_PRIX_PUBLIC_REASONS = Object.freeze({
    'envelope-contact': 'Collision avec un obstacle',
    'course-boundary': 'Sortie de piste',
    'altitude': 'Altitude interdite',
    'low-outside-zone': 'Vol bas hors des zones autorisées',
    'wrong-landing': 'Atterrissage non validé : vérifie le centrage et le bon damier',
    'time-limit': 'Durée maximale de 210 secondes dépassée'
  });

  var A1_PUBLIC_REASONS = Object.freeze({
    'flight-not-observed': 'Décollage non confirmé',
    'wrong-pad': 'Drone pas entièrement sur le damier',
    'landing-timeout': 'Pose immobile sur le damier non confirmée dans le délai'
  });

  var A2_PUBLIC_REASONS = Object.freeze({
    'obstacle-contact': 'Contact avec un obstacle',
    'unsafe-clearance': 'Hauteur ou passage dangereux près de l’obstacle',
    'early-finish': 'Parcours non franchi avant la fin du programme',
    'landing-timeout': 'Pose sur le damier non confirmée dans le délai',
    'wrong-pad': 'Drone pas entièrement sur le damier'
  });

  var A3_PUBLIC_REASONS = Object.freeze({
    'route-incomplete': 'Certaines balises ne sont pas validées (ordre, cap ou hauteur à vérifier)',
    'landing-timeout': 'Pose sur le damier non validée dans le délai',
    'wrong-pad': 'Drone pas entièrement sur le damier'
  });

  var A4_PUBLIC_REASONS = Object.freeze({
    'obstacle-contact': 'Contact avec un obstacle',
    'unsafe-clearance': 'Zone ou hauteur de franchissement non respectée',
    'route-incomplete': 'Franchissement des obstacles incomplet',
    'early-finish': 'Programme terminé avant la fin du parcours',
    'landing-timeout': 'Pose sur la zone d’arrivée non confirmée dans le délai',
    'wrong-pad': 'Drone pas entièrement sur la zone d’arrivée',
    'invalid-start': 'Départ non conforme à la zone bleue'
  });

  var A7_PUBLIC_REASONS = Object.freeze({
    'obstacle-contact': 'Contact avec un obstacle',
    'invalid-start': 'Départ non conforme à la zone bleue',
    'unsafe-h-crossing': 'Franchissement du H hors du passage autorisé',
    'route-incomplete': 'Passage du H non entièrement franchi',
    'wrong-heading': 'Orientation incorrecte après le virage',
    'course-boundary': 'Limite du parcours dépassée',
    'early-finish': 'Fin de parcours ou zone de pose non validée',
    'landing-timeout': 'Pose sur le damier non confirmée dans le délai',
    'wrong-pad': 'Drone pas entièrement sur le damier'
  });

  function classifyMission(raw, evaluation) {
    var status = typeof raw === 'string' ? raw : raw && raw.status;
    // Refuse inherited keys and non-string statuses before consulting the
    // presentation table. Never coerce an untrusted object when reporting it.
    var presentation = typeof status === 'string' &&
      Object.prototype.hasOwnProperty.call(MISSION_STATES, status)
        ? MISSION_STATES[status] : null;
    if (!presentation)
      throw new Error('runtime outcome: invalid mission state: ' +
        (typeof status === 'string' ? status : typeof status));
    var detail = presentation.detail;
    // A reason is displayable only on the authorized Grand Prix oracle's
    // negative result, not on generic statuses or transport TIME_LIMIT.
    var reason = raw && typeof raw === 'object' && raw.reason;
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'grand-prix-route-v2' &&
        Object.prototype.hasOwnProperty.call(GRAND_PRIX_PUBLIC_REASONS, reason))
      detail += ' — ' + GRAND_PRIX_PUBLIC_REASONS[reason];
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'progression-sequence-3d-v1' &&
        Object.prototype.hasOwnProperty.call(A1_PUBLIC_REASONS, reason))
      detail += ' — ' + A1_PUBLIC_REASONS[reason];
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'progression-altitude-3d-v1' &&
        Object.prototype.hasOwnProperty.call(A2_PUBLIC_REASONS, reason))
      detail += ' — ' + A2_PUBLIC_REASONS[reason];
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'progression-orientation-3d-v1' &&
        Object.prototype.hasOwnProperty.call(A3_PUBLIC_REASONS, reason))
      detail += ' — ' + A3_PUBLIC_REASONS[reason];
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'progression-decision-h-v1' &&
        Object.prototype.hasOwnProperty.call(A4_PUBLIC_REASONS, reason))
      detail += ' — ' + A4_PUBLIC_REASONS[reason];
    if (status === 'not-achieved' && evaluation &&
        evaluation.oracle === 'progression-mini-grand-prix-v1' &&
        Object.prototype.hasOwnProperty.call(A7_PUBLIC_REASONS, reason))
      detail += ' — ' + A7_PUBLIC_REASONS[reason];
    return {status: status, state: presentation.state, detail: detail};
  }

  async function evaluateMission(profile, backend) {
    var evaluation = profile && profile.evaluation;
    if (!supportsMissionEvaluation(evaluation))
      return null;
    if (!backend || typeof backend.readActivityOutcome !== 'function')
      throw new Error('runtime outcome: backend mission outcome capability unavailable');
    // Live-world backends may need an explicit causal boundary between the end
    // of interpreter execution and the world evaluator's terminal observation.
    // Generic/mock backends that already return a terminal result remain valid.
    if (typeof backend.completeActivityMission === 'function')
      await backend.completeActivityMission(evaluation);
    return classifyMission(await backend.readActivityOutcome(evaluation), evaluation);
  }

  async function readMissionFailure(profile, backend, error) {
    var evaluation = profile && profile.evaluation;
    // Only the Grand Prix route pilot reports independent safety LAND as
    // TIME_LIMIT even when the 210-s deadline has not expired. Recover an
    // existing *exact-attempt* not-achieved verdict, never infer one from the
    // transport error or broaden this exception to other activities.
    var routeSafetyLand = !!(error && error.code === 'TIME_LIMIT' &&
      evaluation && evaluation.oracle === 'grand-prix-route-v2');
    if (!error || (error.code !== 'UNSAFE_OR_TIMEOUT' && !routeSafetyLand) ||
        !supportsMissionEvaluation(evaluation) ||
        !backend || !backend.capabilities || backend.capabilities.simulationReset !== true ||
        typeof backend.readActivityOutcome !== 'function')
      return null;

    // Prefer an already-latched exact-attempt/exact-oracle world result. Existing
    // evaluators that publish an irreversible failure before Runtime fail-safe can
    // therefore be consumed without inventing any later completion boundary.
    try {
      var latched = classifyMission(await backend.readActivityOutcome(evaluation), evaluation);
      return latched.status === 'not-achieved' ? latched : null;
    } catch (outcomeError) {
      // Missing or another oracle's terminal marker is not itself mission-failure
      // evidence. It may only trigger a bounded, oracle-specific failure probe;
      // stale/malformed evidence and backends without that probe fall back to the
      // original execution failure exactly as before.
      if (!outcomeError || (outcomeError.code !== 'OUTCOME_UNAVAILABLE' && outcomeError.code !== 'OUTCOME_MISMATCH') ||
          typeof backend.probeActivityMissionFailure !== 'function')
        return null;
    }

    try {
      // FAILURE names the selected oracle for the current attempt but does not
      // assert executable completion. A world evaluator may answer only from an
      // irreversible failure it had already observed; otherwise OUTCOME remains
      // unavailable and the original UNSAFE_OR_TIMEOUT classification is kept.
      await backend.probeActivityMissionFailure(evaluation);
      var probed = classifyMission(await backend.readActivityOutcome(evaluation), evaluation);
      return probed.status === 'not-achieved' ? probed : null;
    } catch (probeError) {
      return null;
    }
  }

  return {
    classify: classify,
    isRetryable: isRetryable,
    requiresSafeStop: requiresSafeStop,
    MISSION_EVALUATION_TYPE: MISSION_EVALUATION_TYPE,
    supportsMissionEvaluation: supportsMissionEvaluation,
    classifyMission: classifyMission,
    evaluateMission: evaluateMission,
    readMissionFailure: readMissionFailure
  };
});
