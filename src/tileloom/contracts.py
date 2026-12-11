"""Shared command and persisted value contracts."""

import hashlib
import json
import re


class Invalid(ValueError):
    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.status = status
        self.details = details


def check(condition, message, status=400):
    if not condition:
        raise Invalid(message, status)


def obj(body, required, optional=()):
    check(isinstance(body, dict), 'expected an object')
    missing = set(required).difference(body)
    other = set(body).difference(required, optional)
    check(not missing, f'missing fields: {", ".join(sorted(missing))}')
    check(not other, f'unknown fields: {", ".join(sorted(other))}')
    return body


def name(value, label):
    check(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', value),
          f'{label} must be a short name')
    return value


def integer(value, label, minimum, maximum):
    check(type(value) == int and minimum <= value <= maximum, f'{label} must be {minimum}..{maximum}')
    return value


def note(value, label):
    check(isinstance(value, str) and 1 <= len(value.strip()) <= 240, f'{label} must be nonempty text')
    return value.strip()


def hexbytes(value, label, length=None):
    check(isinstance(value, str) and len(value) % 2 == 0 and re.fullmatch(r'[0-9a-f]+', value),
          f'{label} must be lowercase hex')
    parsed = bytes.fromhex(value)
    check(length is None or len(parsed) == length, f'{label} has the wrong byte length')
    return parsed


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(',', ':'))


def checksum(value):
    data = value if isinstance(value, bytes) else encode(value).encode()
    return hashlib.sha256(data).hexdigest()
