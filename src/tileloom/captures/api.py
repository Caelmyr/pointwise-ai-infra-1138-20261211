"""Persist uniquely identified, sealed edge observations."""

from ..contracts import check, checksum
from ..strips.api import fetch
from .models import CaptureBatch


def lookup(db, strip, run):
    row = db.execute('SELECT * FROM runs WHERE strip=? AND run=?', (strip, run)).fetchone()
    check(row is not None, 'capture run does not exist', 404)
    return dict(row)


def require_sealed(db, strip, run):
    record = lookup(db, strip, run)
    check(record['state'] == 'sealed', 'capture run has not been sealed', 409)
    return record


def observations(db, strip, run, slot=None, batch=None):
    query = '''SELECT slot,flags,score,batch FROM readings WHERE strip=? AND run=?
               AND (? IS NULL OR slot=?) AND (? IS NULL OR batch=?) ORDER BY slot,flags'''
    return [dict(row) for row in db.execute(query, (strip, run, slot, slot, batch, batch))]


def begin(db, strip, run, sensor):
    fetch(db, strip)
    same = db.execute('SELECT sensor FROM runs WHERE strip=? AND run=?', (strip, run)).fetchone()
    if same is not None:
        check(same['sensor'] == sensor, 'run already belongs to another sensor', 409)
        return False
    db.execute('INSERT INTO runs VALUES (?,?,?,\'open\',NULL)', (strip, run, sensor))
    return True


def upload(db, packet):
    config = fetch(db, packet.strip)
    run = lookup(db, packet.strip, packet.run)
    head = (packet.strip, packet.run, packet.batch)
    original = db.execute('SELECT digest,items FROM uploads WHERE strip=? AND run=? AND batch=?', head).fetchone()
    digest = packet.digest()
    if original is not None:
        check(digest == original['digest'], 'upload id already covers different readings', 409)
        return dict(original) | {'created': False}
    check(run['state'] == 'open', 'sealed capture run cannot take new rows', 409)
    known = {(row['slot'], row['flags']) for row in observations(db, packet.strip, packet.run)}
    for reading in packet.observations:
        config.slot(reading.slot)
        check((reading.slot, reading.flags) not in known, 'observation already exists', 409)
    items = len(packet.observations)
    db.execute('INSERT INTO uploads VALUES (?,?,?,?,?)', (*head, digest, items))
    db.executemany('INSERT INTO readings VALUES (?,?,?,?,?,?)',
                   ((packet.strip, packet.run, item.slot, item.flags, item.score, packet.batch)
                    for item in packet.observations))
    return {'digest': digest, 'items': items, 'created': True}


def seal(db, strip, run):
    header = lookup(db, strip, run)
    rows = observations(db, strip, run)
    check(rows, 'capture run has no observations', 409)
    proof = checksum({'strip': strip, 'run': run, 'sensor': header['sensor'],
                      'observations': [{k: v for k, v in row.items() if k != 'batch'} for row in rows]})
    if header['state'] == 'sealed':
        check(proof == header['receipt'], 'stored capture seal does not match the readings', 409)
        return header | {'created': False}
    db.execute('UPDATE runs SET state=\'sealed\',receipt=? WHERE strip=? AND run=?', (proof, strip, run))
    return header | {'state': 'sealed', 'receipt': proof, 'created': True}


def upload_report(db, strip, run, batch):
    lookup(db, strip, run)
    query = 'SELECT digest,items FROM uploads WHERE strip=? AND run=? AND batch=?'
    found = db.execute(query, (strip, run, batch)).fetchone()
    check(found is not None, 'unknown capture upload', 404)
    rows = observations(db, strip, run, batch=batch)
    check(len(rows) == found['items'], 'capture upload count changed', 500)
    material = []
    for row in rows:
        data = {key: row[key] for key in ('slot', 'flags', 'score')}
        material.append(data)
    packet = CaptureBatch.parse({'strip': strip, 'run': run, 'batch': batch, 'rows': material})
    check(packet.digest() == found['digest'], 'capture upload digest changed', 500)
    return dict(found), rows


def read_uploads(db, strip, run, after, limit):
    ticket = lookup(db, strip, run)
    query = '''SELECT batch,digest,items FROM uploads WHERE strip=? AND run=? AND batch>?
               ORDER BY batch LIMIT ?'''
    values = [dict(row) for row in db.execute(query, (strip, run, after, limit + 1))]
    visible = values[:limit]
    return {'run': ticket, 'uploads': visible, 'next_after': visible[-1]['batch'] if len(values) > limit else None}
