"""Screen operator commands for the strip registry and coordinate window."""

from ..contracts import integer, name, obj
from .api import directory, fetch, register, station_layout, station_totals
from .models import labeled_station, parse_registration, read_window, slot_records


def register_strip(db, packet):
    geometry, tiles = parse_registration(packet)
    created = register(db, geometry, tiles)
    return geometry.public() | {'created': created}


def describe(db, packet):
    obj(packet, ('strip',), ('start', 'limit'))
    key = name(packet['strip'], 'strip')
    geometry = fetch(db, key)
    window = read_window(geometry, packet.get('start', 0), packet.get('limit', 20))
    return {'geometry': geometry.public(), 'window': window, 'slots': list(slot_records(geometry, window))}


def list_strips(db, packet):
    obj(packet, (), ('station', 'after', 'limit'))
    station = name(packet['station'], 'station') if 'station' in packet else None
    after = name(packet['after'], 'after') if 'after' in packet else ''
    limit = integer(packet.get('limit', 20), 'limit', 1, 100)
    items = directory(db, station, after, limit)
    page = items[:limit]
    return {'strips': page, 'next': page[-1]['strip'] if len(items) > limit else None}


def overview(db, packet):
    obj(packet, (), ('station',))
    station = name(packet['station'], 'station') if 'station' in packet else None
    rows = [labeled_station(item) for item in station_totals(db) if station is None or item['station'] == station]
    return {
        'stations': rows,
        'strips': sum(row['strips'] for row in rows),
        'registered_bytes': sum(row['bytes'] for row in rows),
    }


def locate(db, packet):
    obj(packet, ('strip', 'byte'))
    geometry = fetch(db, name(packet['strip'], 'strip'))
    position = integer(packet['byte'], 'byte', 0, geometry.length - 1)
    slot, inside = divmod(position, geometry.tile_bytes)
    start, stop = geometry.edge(slot)
    return {'strip': geometry.strip, 'byte': position, 'slot': slot, 'inside': inside,
            'first_byte': start, 'stop_byte': stop}


def capacities(db, packet):
    obj(packet, ('station',))
    station = name(packet['station'], 'station')
    widths = station_layout(db, station)
    return {'station': station, 'widths': widths, 'strips': sum(row['strips'] for row in widths),
            'extent': sum(row['bytes'] for row in widths)}
