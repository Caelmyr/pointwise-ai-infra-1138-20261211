"""Physical geometry and registry bounds for a row of cache tiles."""

from dataclasses import dataclass

from ..contracts import check, checksum, hexbytes, integer, name, obj


@dataclass(frozen=True)
class Geometry:
    strip: str
    station: str
    tile_count: int
    tile_bytes: int
    initial_digest: str

    @property
    def length(self):
        return self.tile_count * self.tile_bytes

    def slot(self, value):
        return integer(value, 'slot', 0, self.tile_count - 1)

    def edge(self, slot):
        index = self.slot(slot)
        left = index * self.tile_bytes
        return left, left + self.tile_bytes

    def byte_window(self, start, stop):
        left = integer(start, 'start', 0, self.length)
        right = integer(stop, 'stop', left, self.length)
        return left, right

    def aligned_slots(self, start, stop):
        left, right = self.byte_window(start, stop)
        check(left < right, 'byte range must cover a tile')
        check(left % self.tile_bytes == 0 and right % self.tile_bytes == 0,
              'byte range must cover only whole tiles', 409)
        return range(left // self.tile_bytes, right // self.tile_bytes)

    def read_tiles(self, values):
        check(isinstance(values, list) and len(values) == self.tile_count,
              'initial image must give every tile')
        return [hexbytes(value, 'tile', self.tile_bytes) for value in values]

    def public(self):
        return {
            'strip': self.strip,
            'station': self.station,
            'tile_count': self.tile_count,
            'tile_bytes': self.tile_bytes,
            'initial_digest': self.initial_digest,
            'extent': self.length,
        }


def parse_registration(packet):
    obj(packet, ('strip', 'station', 'tile_bytes', 'tiles'))
    label = name(packet['strip'], 'strip')
    station = name(packet['station'], 'station')
    width = integer(packet['tile_bytes'], 'tile_bytes', 1, 1024)
    check(isinstance(packet['tiles'], list), 'expected a list of tiles')
    count = integer(len(packet['tiles']), 'tile count', 1, 128)
    provisional = Geometry(label, station, count, width, '')
    tiles = provisional.read_tiles(packet['tiles'])
    return Geometry(label, station, count, width, checksum(b''.join(tiles))), tiles


def read_window(geometry, start, limit):
    offset = integer(start, 'start', 0, geometry.tile_count)
    size = integer(limit, 'limit', 1, 128)
    end = min(offset + size, geometry.tile_count)
    return {'start': offset, 'stop': end, 'first_byte': offset * geometry.tile_bytes,
            'stop_byte': end * geometry.tile_bytes, 'more': end < geometry.tile_count}


def slot_records(geometry, window):
    for slot in range(window['start'], window['stop']):
        start, stop = geometry.edge(slot)
        yield {'slot': slot, 'start': start, 'stop': stop}


def labeled_station(row):
    return {
        'station': row['station'],
        'strips': row['strips'],
        'slots': row['slots'],
        'bytes': row['bytes'],
        'width_range': {'minimum': row['smallest_tile'], 'maximum': row['largest_tile']},
    }
