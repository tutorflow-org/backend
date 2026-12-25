"""Локальная проверка распространённых паролей и списка запрещённых значений."""

from dataclasses import dataclass, field
from functools import cache
from hashlib import sha256
from pathlib import Path

from zxcvbn.frequency_lists import FREQUENCY_LISTS


@cache
def _common() -> frozenset[str]:
    return frozenset(word.casefold() for word in FREQUENCY_LISTS["passwords"])


@dataclass(frozen=True, slots=True)
class PasswordBlocklist:
    extra: frozenset[bytes] = field(repr=False)

    @classmethod
    def load(cls, path: Path | None, checksum: str | None) -> PasswordBlocklist:
        _common()

        if path is None and checksum is None:
            return cls(frozenset())

        if not path or not checksum:
            raise ValueError("Для списка паролей требуются файл и контрольная сумма.")

        content = path.read_bytes()

        if sha256(content).hexdigest() != checksum:
            raise ValueError("Контрольная сумма списка паролей не совпадает.")

        digests = frozenset(bytes.fromhex(line.decode("ascii")) for line in content.splitlines())

        if not digests or any(len(digest) != 32 for digest in digests):
            raise ValueError("Требуется по одному SHA-256 в строке.")

        return cls(digests)

    def contains(self, password: str) -> bool:
        return (
            password.strip().casefold() in _common()
            or sha256(password.encode()).digest() in self.extra
        )
