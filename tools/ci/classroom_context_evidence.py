"""Shared, strict browser journal oracle for the real classroom context witness.

The host supplies canonical course IDs; the page must report the actually
attested native incarnation, not merely the choice displayed by the catalogue.
"""
import hashlib
import json
from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER

from tools.ci.pause_trace_journal import read_events, require_terminal_event


def verify_native_close_document(closing, recovered, returned):
    """Strict browser-side witness; host independently proves GUI exit."""
    if (closing['epoch'] != returned['epoch'] or closing.get('state') != 'PRÊT' or
            closing.get('before') != returned['bytes'] or closing.get('name') != returned['name'] or
            not closing.get('bytes') or closing['bytes'] == closing['before'] or
            'clean' not in closing or closing['clean'] != returned['clean'] or
            closing['bytes'] == closing['clean'] or closing.get('socket') != 1 or
            recovered['epoch'] is not None or recovered.get('state') != 'ERREUR' or
            recovered.get('bytes') != closing['bytes'] or recovered.get('name') != closing['name'] or
            'clean' not in recovered or recovered['clean'] != closing['clean'] or
            recovered.get('socket') != 3 or recovered.get('transportClosed') is not True or
            recovered.get('safetyUnknown') is not True):
        raise RuntimeError('dirty document recovery after native GUI closure unproven')
    return hashlib.sha256(closing['bytes'].encode('utf-8')).hexdigest()


def verify_context_journal(journal, *, a1, a4v1, a4v2, qt_files=None, chrome_files=None,
                           chrome_revocation=False, first_admission=False):
    if qt_files is not None and chrome_files is not None:
        raise RuntimeError('one actual browser file boundary per witness')
    if first_admission and chrome_files is None:
        raise RuntimeError('first document witness requires actual browser-native files')
    if chrome_revocation and chrome_files is None:
        raise RuntimeError('native Chrome revocation requires actual external files')
    events, digest = read_events(journal)
    require_terminal_event(events, 'PASS')
    expected = [('FREE_READY', FREE_FLIGHT_IDENTIFIER), ('CANCELLED', FREE_FLIGHT_IDENTIFIER),
                ('UNAVAILABLE_REFUSED', FREE_FLIGHT_IDENTIFIER), ('FREE_FLIGHT_COMPLETED', FREE_FLIGHT_IDENTIFIER),
                ('FREE_RESET', FREE_FLIGHT_IDENTIFIER), ('REPEAT_A4', a4v1), ('REPEAT_A1', a1),
                ('FREE_REPEAT_READY', FREE_FLIGHT_IDENTIFIER), ('FREE_REPEAT_COMPLETED', FREE_FLIGHT_IDENTIFIER),
                ('FREE_REPEAT_RESET', FREE_FLIGHT_IDENTIFIER),
                ('A4_V1', a4v1), ('A4_DIRTY', a4v1), ('A4_V2_DOCUMENT_RETAINED', a4v2),
                ('A1', a1), ('FREE_RETURN', FREE_FLIGHT_IDENTIFIER), ('A4_V1_RETURN', a4v1),
                ('SAME_CONTEXT_RETAINED', a4v1), ('NEW_DOCUMENT_REFUSED', a4v1), ('NEW_DOCUMENT_CREATED', a4v1)]
    if first_admission:
        expected[:0] = [(stage, None) for stage in (
            'FIRST_ADMISSION_UNAVAILABLE', 'FIRST_ADMISSION_PICKER_READY', 'FIRST_ADMISSION_FILE_SAVED')]
        expected.insert(3, ('FIRST_ADMISSION_RECOVERED', FREE_FLIGHT_IDENTIFIER))
    if qt_files is not None:
        expected.append(('QT_FILE_REBIND', a4v1))
    expected.append(('FOREIGN_DOCUMENT_REFUSED', a4v1))
    if chrome_files is not None:
        expected.extend([('CHROME_PICKER_READY', a4v1), ('CHROME_FILE_INITIAL', a4v1)])
    offline = chrome_files is not None or qt_files is not None
    expected.extend([('RELOAD_DIRTY', a4v1), ('RELOAD_RECOVERED', a4v1),
                     ('INTERRUPTED_LOAD', a4v1), ('INTERRUPTED_RELOAD_RECOVERED', a4v1),
                     ('FREE_AFTER_INTERRUPTION', FREE_FLIGHT_IDENTIFIER),
                     ('TERMINAL_LAND_BEFORE_RELOAD', FREE_FLIGHT_IDENTIFIER),
                     ('TERMINAL_RELOAD_RECOVERED', FREE_FLIGHT_IDENTIFIER),
                     ('TERMINAL_RELOAD_RESET', FREE_FLIGHT_IDENTIFIER),
                     ('TERMINAL_STOP_BEFORE_RELOAD', FREE_FLIGHT_IDENTIFIER),
                     ('STOP_RELOAD_RECOVERED', FREE_FLIGHT_IDENTIFIER),
                     ('STOP_RELOAD_RESET', FREE_FLIGHT_IDENTIFIER)])
    if qt_files is not None:
        expected.extend([('NATIVE_CLOSE_READY', FREE_FLIGHT_IDENTIFIER), ('NATIVE_CLOSE_RECOVERED', None)])
    if chrome_revocation:
        expected.extend((stage, None) for stage in ('CHROME_REVOKE_READY', 'CHROME_REVOKED_SAVE_REFUSED',
            'CHROME_REAUTHORIZE_READY', 'CHROME_REAUTHORIZED'))
    if offline:
        expected.append(('OFFLINE_DOCUMENT', None))
    if chrome_files is not None:
        expected.extend([('CHROME_OFFLINE_OPEN_READY', None), ('CHROME_OFFLINE_OPENED', None)])
    expected.append(('PASS', None if offline else FREE_FLIGHT_IDENTIFIER))
    if [e['stage'] for e in events] != [stage for stage, _ in expected]:
        raise RuntimeError('missing or duplicated real browser transitions')
    values = {e['stage']:e['value'] for e in events}
    for stage, identifier in expected:
        value = values[stage]
        if value['course'] != identifier or value['backendReady'] is not (identifier is not None):
            raise RuntimeError('wrong native observation ' + stage + ': ' + str(value))
    if not values['UNAVAILABLE_REFUSED'].get('userMessage','').startswith('Parcours non démarré :'):
        raise RuntimeError('missing pupil-facing native choice refusal')
    epochs = {stage: value['epoch'] for stage, value in values.items()}
    incarnations = {epochs[s] for s in ('FREE_READY', 'REPEAT_A4', 'REPEAT_A1', 'FREE_REPEAT_READY', 'A4_V1', 'A4_V2_DOCUMENT_RETAINED', 'A1', 'FREE_RETURN', 'A4_V1_RETURN')}
    final = 'A4_V1_RETURN' if qt_files is None else 'QT_FILE_REBIND'
    if (len(incarnations) != 9 or None in incarnations or
            epochs['FREE_READY'] != epochs['CANCELLED'] or
            epochs['FREE_READY'] != epochs['UNAVAILABLE_REFUSED'] or
            epochs['FREE_READY'] != epochs['FREE_FLIGHT_COMPLETED'] or
            epochs['FREE_READY'] != epochs['FREE_RESET'] or
            epochs['FREE_REPEAT_READY'] != epochs['FREE_REPEAT_COMPLETED'] or
            epochs['FREE_REPEAT_READY'] != epochs['FREE_REPEAT_RESET'] or
            epochs['A4_V1'] != epochs['A4_DIRTY'] or
            epochs['A4_V1_RETURN'] != epochs['SAME_CONTEXT_RETAINED'] or
            epochs['A4_V1_RETURN'] != epochs['NEW_DOCUMENT_CREATED'] or
            epochs['A4_V1_RETURN'] != epochs['NEW_DOCUMENT_REFUSED'] or
            epochs[final] != epochs['FOREIGN_DOCUMENT_REFUSED'] or
            epochs['RELOAD_DIRTY'] != epochs[final] or epochs['RELOAD_RECOVERED'] != epochs[final] or
            epochs['INTERRUPTED_LOAD'] != epochs['RELOAD_RECOVERED'] or
            epochs['INTERRUPTED_RELOAD_RECOVERED'] != epochs['INTERRUPTED_LOAD'] or
            epochs['FREE_AFTER_INTERRUPTION'] is None or
            epochs['FREE_AFTER_INTERRUPTION'] in incarnations | {epochs[final]} or
            epochs['PASS'] != (None if offline else epochs['FREE_AFTER_INTERRUPTION'])):
        raise RuntimeError('wrong native incarnation change or refusal')
    flight=values['FREE_FLIGHT_COMPLETED']
    free_bytes=flight.get('bytes')
    if (values['FREE_READY']['state']!='PRÊT' or flight.get('state')!='TERMINÉ'
            or flight.get('transitionBlocked') is not True or flight.get('completionDetail')!='Programme exécuté — drone posé' or not free_bytes
            or not json.loads(free_bytes)['workspace']['blocks']['blocks']
            or values['FREE_RESET']['state']!='PRÊT'
            or values['FREE_RESET'].get('bytes')!=free_bytes or values['A4_V1'].get('bytes')!=free_bytes):
        raise RuntimeError('free flight did not complete/reset safely or preserve the pupil program')
    repeat_stages = ('REPEAT_A4', 'REPEAT_A1', 'FREE_REPEAT_READY', 'FREE_REPEAT_RESET')
    repeated = values['FREE_REPEAT_COMPLETED']
    if ('clean' not in values['FREE_RESET'] or 'clean' not in repeated or
            repeated['clean'] != values['FREE_RESET']['clean'] or
            any(values[stage].get('state') != 'PRÊT' or values[stage].get('bytes') != free_bytes
            or 'clean' not in values[stage] or values[stage]['clean'] != values['FREE_RESET']['clean']
            for stage in repeat_stages) or
            repeated.get('state') != 'TERMINÉ' or repeated.get('bytes') != free_bytes or
            repeated.get('transitionBlocked') is not True or
            repeated.get('completionDetail') != 'Programme exécuté — drone posé'):
        raise RuntimeError('same free-flight program did not complete after repeated context transitions')
    document = values['A4_DIRTY'].get('bytes')
    if (not document or json.loads(document)['activity']['id'] != 'progression-grand-prix-route-v2' or
            not json.loads(document)['workspace']['blocks']['blocks'] or
            any(values[stage].get('bytes') != document for stage in (
                'A4_V2_DOCUMENT_RETAINED', 'A1', 'FREE_RETURN', 'A4_V1_RETURN',
                'SAME_CONTEXT_RETAINED', 'NEW_DOCUMENT_REFUSED')) or
            values['A1'].get('incompatibleRefused') is not True or
            values['SAME_CONTEXT_RETAINED'].get('consentCalls') != 0 or
            values['NEW_DOCUMENT_REFUSED'].get('consentCalls') != 1 or
            values['NEW_DOCUMENT_CREATED'].get('consentCalls') != 2 or
            json.loads(values['NEW_DOCUMENT_CREATED']['bytes'])['workspace'].get('blocks', {}).get('blocks', []) != []):
        raise RuntimeError('context changed the program, bypassed preflight or replaced document without explicit consent')
    if values['FOREIGN_DOCUMENT_REFUSED'].get('foreignDocument') != 'DOCUMENT_IN_USE':
        raise RuntimeError('exclusive native document refusal not observed')
    dirty, restored=values['RELOAD_DIRTY'],values['RELOAD_RECOVERED']
    if (restored.get('state')!='PRÊT' or restored.get('previousEpoch')!=dirty['epoch'] or
        restored.get('bytes')!=dirty.get('bytes') or not restored.get('bytes') or
        restored.get('name')!=dirty.get('name') or restored.get('staleAccepted') is not False or
        len(restored.get('documentEpoch',''))!=32 or len(restored.get('previousDocumentEpoch',''))!=32 or
        restored['documentEpoch']==restored['previousDocumentEpoch']):
        raise RuntimeError('browser reload did not preserve the edited work and revoke its old document')
    interrupted, recovered, returned = (values[s] for s in (
        'INTERRUPTED_LOAD', 'INTERRUPTED_RELOAD_RECOVERED', 'FREE_AFTER_INTERRUPTION'))
    if (interrupted.get('withheld') is not True or
        any(value.get('requested') != FREE_FLIGHT_IDENTIFIER or
            value.get('bytes') != restored['bytes'] or value.get('name') != restored['name'] or
            'clean' not in value or value['clean'] != interrupted['clean']
            for value in (interrupted, recovered, returned)) or
        recovered.get('state') != 'PRÊT' or recovered.get('running') is not False or
        'Contexte demandé non confirmé : Vol libre' not in recovered.get('detail','') or
        'Contexte disponible : A4' not in recovered.get('detail','') or
        returned.get('state') != 'PRÊT' or returned.get('oldWireClosed') is not True):
        raise RuntimeError('interrupted LOAD did not recover exact request, real context and document')
    # Same relation for successful and stopped attempts: doc/capability
    # authority is independent of the pedagogical outcome.
    prior=returned
    for kind, stages, before_state in (
        ('LAND', ('TERMINAL_LAND_BEFORE_RELOAD', 'TERMINAL_RELOAD_RECOVERED',
                  'TERMINAL_RELOAD_RESET'), 'TERMINÉ'),
        ('STOP', ('TERMINAL_STOP_BEFORE_RELOAD', 'STOP_RELOAD_RECOVERED',
                  'STOP_RELOAD_RESET'), 'ARRÊTÉ'),
    ):
        terminal, terminal_recovered, terminal_reset = (values[s] for s in stages)
        if (any(v['epoch'] != prior['epoch'] or v.get('bytes') != prior['bytes'] or
                v.get('name') != prior['name'] or v.get('clean') != prior['clean'] or
                type(v.get('target')) is not bool or v['target'] != prior['target']
                for v in (terminal, terminal_recovered, terminal_reset)) or
            terminal.get('state') != before_state or terminal_recovered.get('state') != 'TERMINÉ' or
            any(v.get('runDisabled') is not True or v.get('contextDisabled') is not True
                for v in (terminal, terminal_recovered)) or
            terminal_recovered.get('resetEnabled') is not True or terminal_recovered.get('resetRequired') is not True or
            terminal_recovered.get('running') is not False or terminal_reset.get('running') is not False or
            len(terminal.get('documentEpoch','')) != 32 or len(terminal_recovered.get('documentEpoch','')) != 32 or
            terminal['documentEpoch'] == terminal_recovered['documentEpoch'] or
            terminal_reset.get('documentEpoch') != terminal_recovered['documentEpoch'] or
            terminal_reset.get('state') != 'PRÊT' or terminal_reset.get('ready') is not True):
            raise RuntimeError(kind+' terminal recovery did not require explicit RESET or preserve document authority')
        if qt_files is not None and (terminal_reset.get('brokerAvailable') is not True or
                (kind == 'STOP' and terminal_recovered.get('brokerDeferred') is not True)):
            raise RuntimeError(kind+' terminal recovery did not separate the native file capability from RESET')
        if kind == 'STOP':
            # Receipt of the exact native read-only capability before reload,
            # after an observed native admitted clock tick and pupil STOP.
            prefix='GP_CONTEXT_V1 RESET_REQUIRED nonce='
            receipt=terminal.get('nativeResetOnly','')
            nonce=receipt[len(prefix):len(prefix)+32]
            if (terminal.get('admitted') is not True or
                terminal['documentEpoch'] != prior['documentEpoch'] or
                len(nonce)!=32 or any(ch not in '0123456789abcdef' for ch in nonce) or
                receipt!=prefix+nonce+' course='+terminal['course']+' epoch='+terminal['epoch']):
                raise RuntimeError('grounded native STOP before reload not established')
        prior=terminal_reset
    # Browser-native socket closure is stronger than the logical transportClosed
    # flags. The rows are only the enumerated retired connections, not an OS
    # resource census or a garbage-collection measurement.
    socket_counts = {'A4_V1_RETURN': 8, 'FOREIGN_DOCUMENT_REFUSED': 1,
                     'RELOAD_RECOVERED': 1, 'FREE_AFTER_INTERRUPTION': 1}
    if qt_files is not None:
        socket_counts['QT_FILE_REBIND'] = 2
    for stage, count in socket_counts.items():
        sockets = values[stage].get('sockets')
        if (type(sockets) is not dict or type(sockets.get('active')) is not int or
                sockets['active'] != 1 or type(sockets.get('retired')) is not list or
                len(sockets['retired']) != count or any(
                    type(row) is not dict or type(row.get('state')) is not int or
                    row['state'] != 3 or row.get('closed') is not True or
                    type(row.get('queued')) is not int or row['queued'] != 0 or
                    type(row.get('listeners')) is not int or row['listeners'] != 0
                    for row in sockets['retired'])):
            raise RuntimeError('actual native WebSocket retirement unproven: ' + stage)
    result = {'journal_sha256': digest, 'worlds': dict(expected),
              'observed_retired_websockets': sum(socket_counts.values())}
    if first_admission:
        unavailable, picker, saved, admitted = (values[stage] for stage in (
            'FIRST_ADMISSION_UNAVAILABLE', 'FIRST_ADMISSION_PICKER_READY',
            'FIRST_ADMISSION_FILE_SAVED', 'FIRST_ADMISSION_RECOVERED'))
        if (any(v['epoch'] is not None or v.get('state') != 'ERREUR' for v in (unavailable, picker, saved)) or
                any(unavailable.get(key) is not True for key in ('draftAbsent', 'authenticated',
                    'newAvailable', 'openAvailable', 'saveAsAvailable', 'saveDisabled',
                    'runDisabled', 'resetDisabled', 'contextDisabled')) or
                type(unavailable.get('socket')) is not int or unavailable['socket'] != 3 or
                unavailable.get('target') is not False or
                type(unavailable.get('toolboxItems')) is not int or unavailable['toolboxItems'] <= 0 or
                unavailable.get('mode') != 'browser-native' or
                json.loads(unavailable['bytes'])['workspace'].get('blocks', {}).get('blocks', []) != [] or
                picker.get('title') != 'WebeeBlocks First Admission File Probe' or picker.get('focused') is not True or
                picker.get('userAgent') != saved.get('userAgent') or 'Chrome/' not in saved.get('userAgent','') or
                'HeadlessChrome/' in saved.get('userAgent','') or
                saved.get('trusted') is not True or saved.get('name') != 'chrome-first-admission.wbb' or
                saved.get('permission') != 'granted' or not saved.get('binding') or
                any(saved.get(key) is not True for key in ('runDisabled','resetDisabled','contextDisabled')) or
                not saved.get('bytes') or saved['bytes'] == unavailable['bytes'] or
                len(json.loads(saved['bytes'])['workspace']['blocks']['blocks']) == 0 or
                saved['bytes'] != free_bytes or
                saved['bytes'] != saved.get('fileBytes') or saved['bytes'] != saved.get('clean') or
                any(admitted.get(key) != saved.get(key) for key in ('bytes','fileBytes','clean','name','binding','permission')) or
                admitted['epoch'] != epochs['FREE_READY'] or admitted.get('state') != 'PRÊT' or
                admitted.get('recovered') is not True or admitted.get('target') is not True or admitted.get('running') is not False or
                len(unavailable.get('documentEpoch','')) != 32 or len(admitted.get('documentEpoch','')) != 32 or
                unavailable['documentEpoch'] == admitted['documentEpoch']):
            raise RuntimeError('first document native interruption/file/admission continuity unproven')
        physical = (chrome_files / 'chrome-first-admission.wbb').read_bytes()
        if physical != saved['bytes'].encode('utf-8'):
            raise RuntimeError('first native file differs from original saved document')
        result['first_admission_document_sha256'] = hashlib.sha256(physical).hexdigest()
    if qt_files is not None:
        result['native_close_dirty_document_sha256'] = verify_native_close_document(
            values['NATIVE_CLOSE_READY'], values['NATIVE_CLOSE_RECOVERED'], returned)
    if offline:
        off=values['OFFLINE_DOCUMENT']
        if (off['epoch'] is not None or off.get('state') != 'ERREUR' or values['PASS'].get('state') != 'ERREUR' or
            off.get('before') != returned['bytes'] or off.get('name') != returned['name'] or
            not off.get('bytes') or off['bytes'] == off['before'] or off.get('savedOrRecovered') != off['bytes'] or
            off.get('target') is not False or type(off.get('socket')) is not int or off['socket'] != 3 or off.get('transportClosed') is not True or
            any(type(off.get(key)) is not int or off[key] != 0 for key in ('queued','listeners')) or
            any(off.get(key) is not True for key in ('safetyUnknown','runDisabled','resetDisabled','contextDisabled')) or
            json.loads(off['newBytes'])['workspace'].get('blocks', {}).get('blocks', []) != []):
            raise RuntimeError('real offline document continuity or native safety interlock unproven')
        result['offline_document_sha256'] = hashlib.sha256(off['bytes'].encode('utf-8')).hexdigest()
        if qt_files is not None and (off.get('recovery') != off['bytes'] or off.get('saved') is not None or off.get('beforeWrite') is not None or
            type(off.get('consentCalls')) is not int or off['consentCalls'] != 1 or any(off.get(key) is not False for key in ('openAvailable','saveAvailable','saveAsAvailable'))):
            raise RuntimeError('closed Qt file broker recovery unproven')
    if qt_files is not None:
        files = values['QT_FILE_REBIND']
        if (files.get('mode') != 'wwi' or 'Firefox/155.0' not in files.get('userAgent','') or
                files.get('firstEpoch') != epochs['A4_V1_RETURN'] or
                len(incarnations | {files.get('intermediateEpoch'), epochs[final]}) != 11 or
                None in {files.get('intermediateEpoch'), epochs[final]} or
                files.get('initial') == files.get('edited')):
            raise RuntimeError('new native Qt broker/epoch/document reauthorization not observed')
        hashes = {}
        for name, field in (('first.wbb','initial'), ('second.wbb','edited')):
            data = (qt_files / name).read_bytes()
            if data != files[field].encode('utf-8'):
                raise RuntimeError('actual native Qt file differs from browser document: ' + name)
            hashes[name] = hashlib.sha256(data).hexdigest()
        if epochs['FREE_AFTER_INTERRUPTION'] == files.get('intermediateEpoch'):
            raise RuntimeError('retired intermediate Qt incarnation reused')
        if (not restored.get('target') or restored.get('name')!='reload.wbb' or
            interrupted.get('target') is not True or recovered.get('target') is not True or
            returned.get('target') is not False):
            raise RuntimeError('native broker target not retained')
        recovered=(qt_files/'reload.wbb').read_bytes()
        if recovered!=restored['bytes'].encode('utf-8'):
            raise RuntimeError('same-file Save after reload did not commit exact bytes')
        hashes['reload.wbb']=hashlib.sha256(recovered).hexdigest()
        result['actual_qt_file_sha256'] = hashes
    if chrome_files is not None:
        picker = values['CHROME_PICKER_READY']
        initial = values['CHROME_FILE_INITIAL']
        native = restored.get('chromeRecovered') or {}
        if (picker.get('focused') is not True or picker.get('title') != 'WebeeBlocks Native File Probe' or
            picker.get('userAgent') != initial.get('userAgent') or picker['epoch'] != epochs[final] or
            initial.get('trusted') is not True or 'Chrome/' not in initial.get('userAgent','') or
            'HeadlessChrome/' in initial.get('userAgent','') or initial['epoch'] != epochs[final] or
            initial.get('name') != 'chrome-reload.wbb' or initial.get('permission') != 'granted' or
            not initial.get('binding') or initial.get('bytes') != initial.get('fileBytes') or
            native.get('binding') != initial['binding'] or native.get('permission') != 'granted' or
            native.get('fileBytes') != initial['bytes'] or initial['bytes'] == restored['bytes'] or
            any(value.get('target') is not True or value.get('name') != initial['name']
                for value in (dirty, restored, interrupted, recovered, returned))):
            raise RuntimeError('genuine Chrome target/permission/reload/save continuity not observed')
        saved = off.get('saved') or {}; before_write = off.get('beforeWrite') or {}
        if (before_write.get('binding') != initial['binding'] or before_write.get('permission') != 'granted' or before_write.get('fileBytes') != restored['bytes'] or
            saved.get('binding') != initial['binding'] or saved.get('permission') != 'granted' or
            saved.get('fileBytes') != off['bytes'] or off.get('recovery') is not None or off.get('consentCalls') != 0 or
            any(off.get(key) is not True for key in ('openAvailable','saveAvailable','saveAsAvailable'))):
            raise RuntimeError('actual offline Chrome file Save/authorization unproven')
        open_ready, opened = values['CHROME_OFFLINE_OPEN_READY'], values['CHROME_OFFLINE_OPENED']
        if (open_ready.get('focused') is not True or open_ready.get('title') != 'WebeeBlocks Offline Open Probe' or
            any(row.get('state') != 'ERREUR' or row['epoch'] is not None for row in (open_ready, opened)) or
            opened.get('trusted') is not True or opened.get('readable') != 'granted' or
            opened.get('target') is not True or opened.get('name') != 'chrome-initial.wbb' or
            opened.get('bytes') != initial['bytes'] or opened.get('fileBytes') != initial['bytes'] or
            any(opened.get(key) is not True for key in ('safetyUnknown','runDisabled','resetDisabled','contextDisabled'))):
            raise RuntimeError('actual offline Chrome Open unproven')
        hashes = {}
        for name, expected_bytes in (('chrome-initial.wbb', initial['bytes']),
                                     ('chrome-recovered.wbb', restored['bytes']),
                                     ('chrome-reload.wbb', off['bytes'])):
            data = (chrome_files / name).read_bytes()
            if data != expected_bytes.encode('utf-8'):
                raise RuntimeError('actual native Chrome file differs from browser document: ' + name)
            hashes[name] = hashlib.sha256(data).hexdigest()
        if chrome_revocation:
            revoke, refused, ready, reauthorized = (values[stage] for stage in (
                'CHROME_REVOKE_READY', 'CHROME_REVOKED_SAVE_REFUSED', 'CHROME_REAUTHORIZE_READY', 'CHROME_REAUTHORIZED'))
            if (any(row['epoch'] is not None or row.get('state') != 'ERREUR'
                    for row in (revoke, refused, ready, reauthorized)) or
                    revoke.get('permission') != 'granted' or revoke.get('name') != initial['name'] or
                    revoke.get('binding') != initial['binding'] or revoke.get('clean') != off['bytes'] or
                    not revoke.get('bytes') or revoke['bytes'] == revoke['clean'] or
                    any(refused.get(key) != revoke.get(key) for key in ('binding','name','bytes','clean')) or
                    refused.get('permission') not in ('prompt','denied') or refused.get('activation') is not False or
                    refused.get('target') is not True or not refused.get('diagnostic') or
                    not refused.get('message','').startswith('Impossible d’enregistrer ce projet') or
                    ready.get('focused') is not True or ready.get('bytes') != revoke['bytes'] or
                    reauthorized.get('trusted') is not True or reauthorized.get('name') != 'chrome-reauthorized.wbb' or
                    reauthorized.get('permission') != 'granted' or not reauthorized.get('binding') or
                    reauthorized['binding'] == initial['binding'] or
                    any(reauthorized.get(key) != revoke['bytes'] for key in ('bytes','fileBytes','clean'))):
                raise RuntimeError('native Chrome refusal or explicit recovery unproven')
            native_grant = json.loads((chrome_files/'chrome-revocation.json').read_text())
            if native_grant != {'origin': revoke.get('origin'),
                    'target': str((chrome_files/'chrome-reload.wbb').resolve()), 'beforeCount': 1, 'afterCount': 0}:
                raise RuntimeError('native Chrome settings grant removal unproven')
            external = (chrome_files/'chrome-reauthorized.wbb').read_bytes()
            if external != revoke['bytes'].encode('utf-8'):
                raise RuntimeError('actual native reauthorized file differs from dirty document')
            hashes['chrome-reauthorized.wbb'] = hashlib.sha256(external).hexdigest()
            result['native_chrome_revocation'] = native_grant
        result['actual_chrome_file_sha256'] = hashes
    return result
