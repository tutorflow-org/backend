"""Доставка писем регистрации в локальный Maildir или через SMTP поверх TLS."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from mailbox import Maildir
from pathlib import Path
from smtplib import SMTP_SSL, SMTPException, SMTPServerDisconnected
from ssl import SSLContext, create_default_context

from ...application.ports import DeliveryFailedError, DeliveryUncertainError, RegistrationMail
from .workers import WorkerPool


def _registration_letter(message: RegistrationMail) -> EmailMessage:
    letter = EmailMessage()
    letter["Message-ID"] = f"<{message.id}@registration.local>"
    letter["To"] = message.recipient
    letter["Subject"] = "Регистрация"
    letter["X-Registration-ID"] = str(message.registration_id)

    letter.set_content(
        f"Код подтверждения: {message.code}" if message.code else "Войдите с прежним паролем.",
        cte="quoted-printable",
    )

    return letter


@dataclass(frozen=True, slots=True)
class LocalMailbox:
    outbox: Maildir
    _writes: WorkerPool

    @classmethod
    @asynccontextmanager
    async def open(cls, directory: Path) -> AsyncGenerator[LocalMailbox]:
        def create_outbox() -> Maildir:
            directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

            return Maildir(str(directory))


        outbox = await asyncio.to_thread(create_outbox)

        try:
            async with aclosing(WorkerPool(1, "maildir")) as writes:
                yield cls(outbox, writes)
        finally:
            await asyncio.to_thread(outbox.close)

    async def accept(self, message: RegistrationMail) -> None:
        letter = _registration_letter(message)

        try:
            await self._writes.run(self.outbox.add, letter)
        except OSError as error:
            raise DeliveryFailedError() from error


@dataclass(frozen=True, slots=True)
class SmtpMailbox:
    host: str
    port: int
    username: str
    password: str = field(repr=False)
    sender: str
    _sends: WorkerPool = field(
        default_factory=lambda: WorkerPool(4, "smtp"), init=False, repr=False
    )
    _tls: SSLContext = field(default_factory=create_default_context, init=False, repr=False)

    async def aclose(self) -> None:
        await self._sends.aclose()

    def _send(self, letter: EmailMessage) -> None:
        accepted = False

        try:
            with SMTP_SSL(self.host, self.port, context=self._tls, timeout=10) as client:
                client.login(self.username, self.password)

                try:
                    client.send_message(letter)
                except OSError as error:
                    if isinstance(error, SMTPException) and not isinstance(
                        error, SMTPServerDisconnected
                    ):
                        raise DeliveryFailedError() from error

                    raise DeliveryUncertainError() from error

                accepted = True
        except OSError as error:
            if not accepted:
                raise DeliveryFailedError() from error

            logging.getLogger(__name__).warning("smtp_close_failed")

    async def accept(self, message: RegistrationMail) -> None:
        letter = _registration_letter(message)
        letter["From"] = self.sender

        letter.replace_header("Message-ID", f"<{message.id}@{self.sender.rsplit('@', 1)[1]}>")

        await self._sends.run(self._send, letter)
