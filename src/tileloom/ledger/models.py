"""Audit positions and work lifecycle labels."""

from ..contracts import integer, name, obj


def timeline_request(packet):
    obj(packet, ('strip',), ('after', 'limit'))
    strip = name(packet['strip'], 'strip')
    after = integer(packet.get('after', -1), 'after', -1, 2**53 - 1)
    limit = integer(packet.get('limit', 20), 'limit', 1, 100)
    return strip, after, limit


def work_request(packet):
    obj(packet, ('strip', 'work'))
    return name(packet['strip'], 'strip'), name(packet['work'], 'work')


def publication_request(packet):
    obj(packet, ('strip',), ('after', 'limit'))
    strip = name(packet['strip'], 'strip')
    after = name(packet['after'], 'after') if 'after' in packet else ''
    limit = integer(packet.get('limit', 20), 'limit', 1, 100)
    return strip, after, limit


def status(receipt, stage, generation):
    if receipt is not None:
        return 'published'
    if generation > stage['base_generation']:
        return 'prepared-on-older-image'
    return 'prepared'


def page(values, limit, key):
    visible = values[:limit]
    return {'items': visible, 'next_after': visible[-1][key] if len(values) > limit else None}


def activity_summary(records):
    kinds = {'initial': 0, 'layer': 0, 'repair': 0}
    slots = {}
    for index in records:
        kinds[index['action']] += 1
        for slot in index['slots']:
            slots[slot] = slots.get(slot, 0) + 1
    return {'actions': kinds, 'by_slot': [{'slot': slot, 'changes': value} for slot, value in sorted(slots.items())]}
