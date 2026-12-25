"""Доставка писем регистрации в локальный Maildir или через SMTP поверх TLS."""

import logging
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from mailbox import Maildir
from pathlib import Path
from smtplib import SMTP_SSL, SMTPException, SMTPServerDisconnected
from ssl import SSLContext, create_default_context

from anyio import CapacityLimiter, to_thread

from ...application.ports import DeliveryFailedError, DeliveryUncertainError, RegistrationMail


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
    _writes: CapacityLimiter = field(
        default_factory=lambda: CapacityLimiter(1), init=False, repr=False
    )

    @classmethod
    @contextmanager
    def open(cls, directory: Path) -> Generator[LocalMailbox]:
        directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

        with closing(Maildir(str(directory))) as outbox:
            yield cls(outbox)

    async def accept(self, message: RegistrationMail) -> None:
        letter = _registration_letter(message)

        try:
            await to_thread.run_sync(self.outbox.add, letter, limiter=self._writes)
        except OSError as error:
            raise DeliveryFailedError() from error


@dataclass(frozen=True, slots=True)
class SmtpMailbox:
    host: str
    port: int
    username: str
    password: str = field(repr=False)
    sender: str
    _sends: CapacityLimiter = field(
        default_factory=lambda: CapacityLimiter(4), init=False, repr=False
    )
    _tls: SSLContext = field(default_factory=create_default_context, init=False, repr=False)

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

        await to_thread.run_sync(self._send, letter, limiter=self._sends)
