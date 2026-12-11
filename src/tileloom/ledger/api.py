"""Cross-check cache version records against work and capture receipts."""

from ..captures.api import require_sealed
from ..contracts import check
from ..images.api import current, display_version, version_at, version_by_source
from ..images.models import render_digest
from ..receiver.api import receipt
from ..repairs.api import load
from ..repairs.models import fingerprint
from .models import status


def matches_publication(found, published, plan, seal):
    observed = found['version']
    expected = display_version(published)
    same_material = observed == expected and found['before_generation'] + 1 == expected['generation']
    same_work = found['work'] == plan['work'] == expected['source']
    same_seal = found['run'] == plan['run'] and found['seal'] == plan['seal'] == seal
    same_proof = found['proof'] == published['request_digest'] == plan['proof']
    same_targets = found['targets'] == [item['slot'] for item in plan['targets']]
    return same_material and same_work and same_seal and same_proof and same_targets


def verify_work(db, strip, work):
    plan = load(db, strip, work)
    found = receipt(db, strip, work)
    geometry, generation, tiles = current(db, strip)
    published = version_by_source(db, strip, 'repair', work)
    seal = require_sealed(db, strip, plan['run'])['receipt']
    check((found is None) == (published is None), 'version and work receipt disagree', 500)
    verified = plan['proof'] == fingerprint(plan) and plan['seal'] == seal
    result = {'strip': strip, 'work': work, 'state': status(found, plan, generation),
              'current_generation': generation, 'current_digest': render_digest(tiles),
              'source_seal': seal, 'proof_valid': verified, 'active': False, 'published_generation': None}
    if found is not None:
        result['proof_valid'] = verified and matches_publication(found, published, plan, seal)
        result['published_generation'] = published['generation']
        result['active'] = generation == published['generation'] and result['current_digest'] == published['digest']
    return result


def activity(db, strip, start, stop):
    query = '''SELECT * FROM versions WHERE strip=? AND generation>? AND generation<=? ORDER BY generation'''
    return [display_version(row) for row in db.execute(query, (strip, start, stop))]


def audit_version(db, strip, generation):
    row = version_at(db, strip, generation)
    check(row is not None, 'unknown render generation', 404)
    _, active, tiles = current(db, strip)
    public = display_version(row)
    current_digest = render_digest(tiles)
    parent = version_at(db, strip, generation - 1)
    if generation == 0:
        check(row['action'] == 'initial' and parent is None, 'first render version is not an initial image', 500)
    else:
        check(parent is not None and row['action'] in ('layer', 'repair'), 'render generation has no parent', 500)
    parent_digest = parent['digest'] if parent is not None else None
    found = receipt(db, strip, row['source']) if row['action'] == 'repair' else None
    check(row['action'] != 'repair' or found is not None, 'repair version has no receipt', 500)
    receipt_valid = None
    if found is not None:
        receipt_valid = verify_work(db, strip, row['source'])['proof_valid']
    return {'strip': strip, **public, 'is_head': generation == active,
            'head_digest_matches': public['digest'] == current_digest if generation == active else None,
            'parent_digest': parent_digest, 'repair_proof': found['proof'] if found is not None else None,
            'receipt_valid': receipt_valid}


def current_proofs(db, strip):
    _, head, tiles = current(db, strip)
    row = version_at(db, strip, head)
    check(row is not None, 'no active version', 500)
    version = display_version(row)
    action = version['action']
    attested = None
    if action == 'repair':
        inspected = verify_work(db, strip, version['source'])
        attested = inspected['proof_valid'] and inspected['active']
    return {'strip': strip, 'active': version, 'content_valid': version['digest'] == render_digest(tiles),
            'receipt_valid': attested}
