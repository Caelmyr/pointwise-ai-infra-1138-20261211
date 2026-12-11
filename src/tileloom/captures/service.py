"""Camera and inspection commands."""

from ..contracts import integer, name, obj
from ..strips.api import fetch
from .api import begin, lookup, observations, read_uploads, seal, upload, upload_report
from .models import CaptureBatch, mask_counts


def start_run(db, packet):
    obj(packet, ('strip', 'run', 'sensor'))
    strip, run, sensor = (name(packet[key], key) for key in ('strip', 'run', 'sensor'))
    created = begin(db, strip, run, sensor)
    return lookup(db, strip, run) | {'created': created}


def record_capture(db, packet):
    parsed = CaptureBatch.parse(packet)
    result = upload(db, parsed)
    return {'strip': parsed.strip, 'run': parsed.run, 'batch': parsed.batch, **result}


def seal_run(db, packet):
    obj(packet, ('strip', 'run'))
    strip, run = (name(packet[key], key) for key in ('strip', 'run'))
    return seal(db, strip, run)


def list_observations(db, packet):
    obj(packet, ('strip', 'run'), ('slot', 'offset', 'limit'))
    strip, run = (name(packet[key], key) for key in ('strip', 'run'))
    current = lookup(db, strip, run)
    slot = fetch(db, strip).slot(packet['slot']) if 'slot' in packet else None
    offset = integer(packet.get('offset', 0), 'offset', 0, 1024)
    limit = integer(packet.get('limit', 40), 'limit', 1, 256)
    all_rows = observations(db, strip, run, slot)
    page = all_rows[offset:offset + limit]
    return {'run': current, 'total': len(all_rows), 'rows': page, 'masks': mask_counts(all_rows),
            'next': offset + limit if offset + limit < len(all_rows) else None}


def inspect_upload(db, packet):
    obj(packet, ('strip', 'run', 'batch'))
    strip, run, batch = (name(packet[key], key) for key in ('strip', 'run', 'batch'))
    header, rows = upload_report(db, strip, run, batch)
    slots = sorted({row['slot'] for row in rows})
    return {'strip': strip, 'run': run, 'batch': batch, **header, 'slots': slots,
            'masks': mask_counts(rows), 'rows': rows}


def list_uploads(db, packet):
    obj(packet, ('strip', 'run'), ('after', 'limit'))
    strip, run = (name(packet[key], key) for key in ('strip', 'run'))
    after = name(packet['after'], 'after') if 'after' in packet else ''
    limit = integer(packet.get('limit', 20), 'limit', 1, 100)
    return read_uploads(db, strip, run, after, limit)
