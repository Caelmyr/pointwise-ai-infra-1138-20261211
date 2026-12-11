"""Edge reading comparisons and supervisor proposals."""

from dataclasses import dataclass

from ..captures.models import MASKS
from ..contracts import check, integer, name, note, obj


@dataclass(frozen=True)
class Mark:
    strip: str
    run: str
    slot: int
    replacement: str
    note: str

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run', 'slot', 'replacement', 'note'))
        return cls(name(packet['strip'], 'strip'), name(packet['run'], 'run'),
                   integer(packet['slot'], 'slot', 0, 127), packet['replacement'],
                   note(packet['note'], 'note'))


def simple_difference(profile, control, trial):
    start = profile.get(control)
    stop = profile.get(trial)
    missing = [flag for flag in (control, trial) if flag not in profile]
    delta = stop - start if not missing else None
    return {'start': start, 'stop': stop, 'missing': missing, 'delta': delta}


def distribution(rows):
    counts = {'positive': 0, 'negative': 0, 'equal': 0, 'unobserved': 0}
    for entry in rows:
        delta = entry['comparison']['delta']
        if delta is None:
            counts['unobserved'] += 1
        elif delta > 0:
            counts['positive'] += 1
        elif delta < 0:
            counts['negative'] += 1
        else:
            counts['equal'] += 1
    return counts


@dataclass(frozen=True)
class Comparison:
    strip: str
    run: str
    control: str
    trial: str

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run'), ('control', 'trial'))
        strip, run = (name(packet[key], key) for key in ('strip', 'run'))
        control = packet.get('control', '000')
        trial = packet.get('trial', '111')
        check(control in MASKS and trial in MASKS and control != trial, 'choose two different capture masks')
        return cls(strip, run, control, trial)


@dataclass(frozen=True)
class InteractionQuery:
    strip: str
    run: str
    threshold: int
    slot: int | None = None

    @classmethod
    def parse(cls, packet):
        obj(packet, ('strip', 'run', 'threshold'), ('slot',))
        strip, run = (name(packet[key], key) for key in ('strip', 'run'))
        threshold = integer(packet['threshold'], 'threshold', 1, 10_000_000_000)
        slot = integer(packet['slot'], 'slot', 0, 127) if 'slot' in packet else None
        return cls(strip, run, threshold, slot)


def extent(rows):
    observed = [(item['comparison']['delta'], item['slot']) for item in rows
                if item['comparison']['delta'] is not None]
    if not observed:
        return {'count': 0, 'minimum': None, 'maximum': None}
    minimum, maximum = min(observed)[0], max(observed)[0]
    return {'count': len(observed), 'minimum': minimum, 'maximum': maximum,
            'min_slots': [slot for value, slot in observed if value == minimum],
            'max_slots': [slot for value, slot in observed if value == maximum]}
