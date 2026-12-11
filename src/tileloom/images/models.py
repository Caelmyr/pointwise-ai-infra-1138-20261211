"""Material supplied by the independent layer publisher."""

from dataclasses import dataclass

from ..contracts import check, checksum, hexbytes, integer, name, obj


@dataclass(frozen=True)
class Publication:
    strip: str
    source: str
    generation: int
    tiles: list

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'source', 'expect_generation', 'tiles'))
        strip = name(packet['strip'], 'strip')
        source = name(packet['source'], 'source')
        generation = integer(packet['expect_generation'], 'expect_generation', 0, 2**53 - 1)
        tiles = packet['tiles']
        check(isinstance(tiles, list) and 1 <= len(tiles) <= 128, 'supply 1..128 tile updates')
        return cls(strip, source, generation, tiles)

    def replacements(self, geometry):
        values = {}
        for record in self.tiles:
            obj(record, ('slot', 'data'))
            slot = geometry.slot(record['slot'])
            check(slot not in values, 'duplicate publication slot')
            values[slot] = hexbytes(record['data'], 'data', geometry.tile_bytes)
        return dict(sorted(values.items()))

    def fingerprint(self, replacements):
        return checksum([self.generation, [[key, data.hex()] for key, data in replacements.items()]])


def render_digest(tiles):
    return checksum(b''.join(tiles))


def fingerprint_window(geometry, tiles, first, stop):
    records = []
    for slot in range(first, stop):
        left, right = geometry.edge(slot)
        records.append({'slot': slot, 'start': left, 'stop': right, 'digest': checksum(tiles[slot])})
    return records
