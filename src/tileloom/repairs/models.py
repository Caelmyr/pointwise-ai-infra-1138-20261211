"""An immutable renderer work packet, measured in byte ranges."""

from dataclasses import dataclass

from ..contracts import check, checksum, integer, name, obj


LAYOUTS = ('spans', 'stripe')


@dataclass(frozen=True)
class Request:
    strip: str
    run: str
    work: str
    layout: str
    slots: list

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run', 'work', 'layout', 'slots'))
        strip, run, work = (name(packet[key], key) for key in ('strip', 'run', 'work'))
        layout, slots = packet['layout'], packet['slots']
        check(layout in LAYOUTS, 'unknown renderer packet layout')
        check(isinstance(slots, list) and 1 <= len(slots) <= 128, 'supply 1..128 reviewed slots')
        return cls(strip, run, work, layout, slots)


@dataclass(frozen=True)
class ThresholdRequest:
    """Diagnosis-driven preparation: coordinates come from the interaction report."""

    strip: str
    run: str
    work: str
    layout: str
    threshold: int

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run', 'work', 'layout', 'threshold'))
        strip, run, work = (name(packet[key], key) for key in ('strip', 'run', 'work'))
        layout = packet['layout']
        check(layout in LAYOUTS, 'unknown renderer packet layout')
        threshold = integer(packet['threshold'], 'threshold', 1, 10_000_000_000)
        return cls(strip, run, work, layout, threshold)


def instructions(layout, geometry, current, replacements):
    positions = sorted(replacements)
    ranges = []
    for slot in positions:
        if ranges and ranges[-1][1] == slot:
            ranges[-1][1] = slot + 1
        else:
            ranges.append([slot, slot + 1])
    if layout == 'stripe':
        ranges = [[positions[0], positions[-1] + 1]]
    return [{'start': left * geometry.tile_bytes,
             'data': b''.join(replacements.get(slot, current[slot]) for slot in range(left, right)).hex()}
            for left, right in ranges]


def measurements(writes):
    return {'commands': len(writes), 'payload_bytes': sum(len(row['data']) // 2 for row in writes)}


def fingerprint(plan):
    return checksum({key: value for key, value in plan.items() if key != 'proof'})


@dataclass(frozen=True)
class Limits:
    commands: int
    payload: int

    @classmethod
    def parse(cls, packet):
        obj(packet, ('commands', 'payload_bytes'))
        return cls(integer(packet['commands'], 'commands', 1, 128),
                   integer(packet['payload_bytes'], 'payload_bytes', 1, 131072))

    def compare(self, counts):
        slack = {'commands': self.commands - counts['commands'], 'payload_bytes': self.payload - counts['payload_bytes']}
        return {'fits': all(value >= 0 for value in slack.values()), 'remaining': slack}


def occupied_intervals(writes):
    ranges = []
    for instruction in writes:
        start = instruction['start']
        size = len(instruction['data']) // 2
        ranges.append({'start': start, 'stop': start + size, 'bytes': size})
    return ranges
