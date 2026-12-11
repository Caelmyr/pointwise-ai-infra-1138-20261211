"""Cache strip registry and initial material."""

from ..contracts import check, encode
from .models import Geometry


def fetch(db, key):
    row = db.execute('SELECT * FROM strips WHERE strip=?', (key,)).fetchone()
    check(row is not None, 'unknown strip', 404)
    return Geometry(**dict(row))


def register(db, geometry, content):
    existing = db.execute('SELECT * FROM strips WHERE strip=?', (geometry.strip,)).fetchone()
    if existing is not None:
        check(Geometry(**dict(existing)) == geometry, 'strip already belongs to another geometry', 409)
        initial = db.execute('SELECT action,digest FROM versions WHERE strip=? AND generation=0',
                             (geometry.strip,)).fetchone()
        check(initial is not None and initial['action'] == 'initial', 'strip has no original image record', 500)
        check(initial['digest'] == geometry.initial_digest, 'strip original material digest changed', 500)
        return False
    db.execute('''INSERT INTO strips (strip,station,tile_count,tile_bytes,initial_digest)
                  VALUES (:strip,:station,:tile_count,:tile_bytes,:initial_digest)''', geometry.public())
    db.executemany('INSERT INTO cache VALUES (?,?,?)', ((geometry.strip, index, data)
                                                       for index, data in enumerate(content)))
    db.execute('''INSERT INTO versions (strip,generation,action,source,digest,slots)
                  VALUES (?,0,'initial','registry',?,?)''',
               (geometry.strip, geometry.initial_digest, encode(list(range(geometry.tile_count)))))
    return True


def directory(db, station=None, after='', limit=20):
    query = '''
        SELECT s.*, max(v.generation) AS generation FROM strips s JOIN versions v USING(strip)
        WHERE s.strip > ? AND (? IS NULL OR s.station=?) GROUP BY s.strip
        ORDER BY s.strip LIMIT ?
    '''
    rows = db.execute(query, (after, station, station, limit + 1))
    return [dict(row) for row in rows]


def station_totals(db):
    query = '''
        SELECT station,count(*) AS strips,sum(tile_count) AS slots,
        sum(tile_count*tile_bytes) AS bytes,min(tile_bytes) AS smallest_tile,
        max(tile_bytes) AS largest_tile
        FROM strips GROUP BY station ORDER BY station
    '''
    return [dict(row) for row in db.execute(query)]


def station_layout(db, station):
    query = '''SELECT tile_bytes, count(*) AS strips, sum(tile_count) AS slots
               FROM strips WHERE station=? GROUP BY tile_bytes ORDER BY tile_bytes'''
    rows = db.execute(query, (station,))
    widths = []
    for row in rows:
        width = row['tile_bytes']
        total_slots = row['slots']
        widths.append({'tile_bytes': width, 'strips': row['strips'], 'slots': total_slots,
                       'bytes': width * total_slots})
    return widths
