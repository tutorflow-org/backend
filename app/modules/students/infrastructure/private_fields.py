"""Защита личного текста с привязкой к владельцу, карточке и назначению поля."""

import secrets
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class PrivateFields:
    def __init__(self, key: bytes):
        self.cipher = AESGCM(key)

    def encrypt(
        self, value: str | None, tutor_id: UUID, student_id: UUID, field: str
    ) -> bytes | None:
        if value is None:
            return None

        nonce = secrets.token_bytes(12)
        context = b"students:v1:" + tutor_id.bytes + student_id.bytes + field.encode()

        return b"\x01" + nonce + self.cipher.encrypt(nonce, value.encode(), context)

    def decrypt(
        self, value: bytes | None, tutor_id: UUID, student_id: UUID, field: str
    ) -> str | None:
        if value is None:
            return None

        if value[:1] != b"\x01":
            raise ValueError("Неизвестная версия ключа карточки.")

        context = b"students:v1:" + tutor_id.bytes + student_id.bytes + field.encode()

        return self.cipher.decrypt(value[1:13], value[13:], context).decode()
