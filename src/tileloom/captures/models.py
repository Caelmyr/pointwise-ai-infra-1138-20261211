"""A camera records one fixed-coordinate edge score per switch mask."""

from dataclasses import dataclass

from ..contracts import check, checksum, integer, name, obj


MASKS = tuple(f'{index:03b}' for index in range(8))


@dataclass(frozen=True)
class Observation:
    slot: int
    flags: str
    score: int

    @classmethod
    def parse(cls, row):
        obj(row, ('slot', 'flags', 'score'))
        slot = integer(row['slot'], 'slot', 0, 127)
        check(isinstance(row['flags'], str) and row['flags'] in MASKS, 'flags must be a three-bit mask')
        score = integer(row['score'], 'score', -1_000_000_000, 1_000_000_000)
        return cls(slot, row['flags'], score)

    def public(self):
        return {'slot': self.slot, 'flags': self.flags, 'score': self.score}


@dataclass(frozen=True)
class CaptureBatch:
    strip: str
    run: str
    batch: str
    observations: tuple[Observation, ...]

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run', 'batch', 'rows'))
        raw = packet['rows']
        check(isinstance(raw, list) and 1 <= len(raw) <= 256, 'upload size must be 1..256')
        records = tuple(sorted((Observation.parse(row) for row in raw), key=lambda row: (row.slot, row.flags)))
        keys = {(row.slot, row.flags) for row in records}
        check(len(keys) == len(records), 'duplicate slot and flag in upload')
        return cls(name(packet['strip'], 'strip'), name(packet['run'], 'run'),
                   name(packet['batch'], 'batch'), records)

    def digest(self):
        return checksum({'run': self.run, 'observations': [item.public() for item in self.observations]})


def mask_counts(rows):
    totals = {label: 0 for label in MASKS}
    for row in rows:
        totals[row['flags']] += 1
    return totals


def per_slot(rows):
    slots = {}
    for row in rows:
        slots.setdefault(row['slot'], {})[row['flags']] = row['score']
    return slots
