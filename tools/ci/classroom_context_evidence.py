"""Shared, strict browser journal oracle for the real classroom context witness.

The host supplies canonical course IDs; the page must report the actually
attested native incarnation, not merely the choice displayed by the catalogue.
"""
import hashlib
import json

from tools.ci.pause_trace_journal import read_events, require_terminal_event


def verify_context_journal(journal, *, a1, a4v1, a4v2, qt_files=None):
    events, digest = read_events(journal)
    require_terminal_event(events, 'PASS')
    expected = [('NEUTRAL', 'home'), ('CANCELLED', 'home'), ('UNAVAILABLE_REFUSED', 'home'),
                ('A4_V1', a4v1), ('A4_DIRTY', a4v1), ('A4_V2_DOCUMENT_RETAINED', a4v2),
                ('A1', a1), ('A4_V1_RETURN', a4v1),
                ('SAME_CONTEXT_RETAINED', a4v1), ('NEW_DOCUMENT_REFUSED', a4v1), ('NEW_DOCUMENT_CREATED', a4v1)]
    if qt_files is not None:
        expected.append(('QT_FILE_REBIND', a4v1))
    expected.extend([('FOREIGN_DOCUMENT_REFUSED', a4v1), ('RELOAD_DIRTY', a4v1), ('RELOAD_RECOVERED', a4v1), ('PASS', a4v1)])
    if [e['stage'] for e in events] != [stage for stage, _ in expected]:
        raise RuntimeError('missing or duplicated real browser transitions')
    values = {e['stage']:e['value'] for e in events}
    for stage, identifier in expected:
        value = values[stage]
        if value['course'] != identifier or value['backendReady'] != (identifier not in ('home', None)):
            raise RuntimeError('wrong native observation ' + stage + ': ' + str(value))
    if not values['UNAVAILABLE_REFUSED'].get('userMessage','').startswith('Parcours non démarré :'):
        raise RuntimeError('missing pupil-facing native choice refusal')
    epochs = {stage: value['epoch'] for stage, value in values.items()}
    incarnations = {epochs[s] for s in ('NEUTRAL', 'A4_V1', 'A4_V2_DOCUMENT_RETAINED', 'A1', 'A4_V1_RETURN')}
    final = 'A4_V1_RETURN' if qt_files is None else 'QT_FILE_REBIND'
    if (len(incarnations) != 5 or None in incarnations or
            epochs['NEUTRAL'] != epochs['CANCELLED'] or
            epochs['NEUTRAL'] != epochs['UNAVAILABLE_REFUSED'] or
            epochs['A4_V1'] != epochs['A4_DIRTY'] or
            epochs['A4_V1_RETURN'] != epochs['SAME_CONTEXT_RETAINED'] or
            epochs['A4_V1_RETURN'] != epochs['NEW_DOCUMENT_CREATED'] or
            epochs['A4_V1_RETURN'] != epochs['NEW_DOCUMENT_REFUSED'] or
            epochs[final] != epochs['FOREIGN_DOCUMENT_REFUSED'] or
            epochs['RELOAD_DIRTY'] != epochs[final] or epochs['RELOAD_RECOVERED'] != epochs[final] or
            epochs['PASS'] != epochs['RELOAD_RECOVERED']):
        raise RuntimeError('wrong native incarnation change or refusal')
    document = values['A4_DIRTY'].get('bytes')
    if (not document or json.loads(document)['activity']['id'] != 'progression-grand-prix-a4-v1' or
            not json.loads(document)['workspace']['blocks']['blocks'] or
            any(values[stage].get('bytes') != document for stage in (
                'A4_V2_DOCUMENT_RETAINED', 'A1', 'A4_V1_RETURN',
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
    result = {'journal_sha256': digest, 'worlds': dict(expected)}
    if qt_files is not None:
        files = values['QT_FILE_REBIND']
        if (files.get('mode') != 'wwi' or 'Firefox/155.0' not in files.get('userAgent','') or
                files.get('firstEpoch') != epochs['A4_V1_RETURN'] or
                len(incarnations | {files.get('intermediateEpoch'), epochs[final]}) != 7 or
                None in {files.get('intermediateEpoch'), epochs[final]} or
                files.get('initial') == files.get('edited')):
            raise RuntimeError('new native Qt broker/epoch/document reauthorization not observed')
        hashes = {}
        for name, field in (('first.wbb','initial'), ('second.wbb','edited')):
            data = (qt_files / name).read_bytes()
            if data != files[field].encode('utf-8'):
                raise RuntimeError('actual native Qt file differs from browser document: ' + name)
            hashes[name] = hashlib.sha256(data).hexdigest()
        if not restored.get('target') or restored.get('name')!='reload.wbb':
            raise RuntimeError('native broker target not retained')
        recovered=(qt_files/'reload.wbb').read_bytes()
        if recovered!=restored['bytes'].encode('utf-8'):
            raise RuntimeError('same-file Save after reload did not commit exact bytes')
        hashes['reload.wbb']=hashlib.sha256(recovered).hexdigest()
        result['actual_qt_file_sha256'] = hashes
    return result
