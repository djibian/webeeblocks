"""Shared, strict browser journal oracle for the real classroom context witness.

The host supplies canonical course IDs; the page must report the actually
attested native incarnation, not merely the choice displayed by the catalogue.
"""
from tools.ci.pause_trace_journal import read_events, require_terminal_event

STAGES = ['NEUTRAL', 'CANCELLED', 'UNAVAILABLE_REFUSED', 'A4_V1', 'DIRTY_REFUSED',
          'A4_V2_DOCUMENT_RETAINED', 'A1', 'A4_V1_RETURN', 'FOREIGN_DOCUMENT_REFUSED', 'RELOAD_REFUSED', 'PASS']


def verify_context_journal(journal, *, a1, a4v1, a4v2):
    events, digest = read_events(journal)
    require_terminal_event(events, 'PASS')
    if [e['stage'] for e in events] != STAGES:
        raise RuntimeError('missing or duplicated real browser transitions')
    expected = {0: 'home', 1: 'home', 2: 'home', 3: a4v1, 4: a4v1, 5: a4v2,
                6: a1, 7: a4v1, 8: a4v1, 9: None, 10: None}
    for i, identifier in expected.items():
        value = events[i]['value']
        if value['course'] != identifier or value['backendReady'] != (3 <= i <= 8):
            raise RuntimeError('wrong native observation ' + str(events[i]))
    epochs = [e['value']['epoch'] for e in events]
    if (len({epochs[i] for i in (0, 3, 5, 6, 7)}) != 5 or
            epochs[0] != epochs[1] or epochs[0] != epochs[2] or
            epochs[3] != epochs[4] or epochs[7] != epochs[8] or epochs[9] is not None or epochs[10] is not None):
        raise RuntimeError('wrong native incarnation change or refusal')
    if events[8]['value'].get('foreignDocument') != 'DOCUMENT_IN_USE':
        raise RuntimeError('exclusive native document refusal not observed')
    if any(events[i]['value']['state'] != 'ERREUR' or events[i]['value']['activity'] is not None
           for i in (9,10)):
        raise RuntimeError('browser reload acquired a context or did not fail closed')
    return {'journal_sha256': digest, 'worlds': expected}
