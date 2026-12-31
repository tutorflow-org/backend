"""Поля HTTP-запросов, команды сервисов и публичные ответы аккаунтов."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StrictBool

from ..application import Login, NewPassword, ProfileChanges, StartRegistration


class RegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr = Field(min_length=10, max_length=128)
    password_confirmation: SecretStr = Field(min_length=1, max_length=128)
    invitation_token: SecretStr | None = Field(
        default=None, min_length=1, max_length=512, repr=False
    )

    def command(self) -> StartRegistration:
        return StartRegistration(
            email=self.email,
            invitation_token=self.invitation_token.get_secret_value()
            if self.invitation_token is not None
            else None,
            password=self.password.get_secret_value(),
            confirmation=self.password_confirmation.get_secret_value(),
        )


class RegistrationReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_id: UUID


class ConfirmRegistration(RegistrationReference):
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class RegistrationView(RegistrationReference):
    model_config = ConfigDict(from_attributes=True)

    message: str = "Проверьте почту"
    expires_in: int
    retry_after: int


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)
    remember: StrictBool = False

    def command(self) -> Login:
        return Login(self.email, self.password.get_secret_value(), self.remember)


class SessionView(BaseModel):
    account_id: UUID
    remember: bool


class UpdateProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, json_schema_extra={"minProperties": 1})

    name: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=128)

    def command(self) -> ProfileChanges:
        return ProfileChanges(**self.model_dump(exclude_unset=True))


class ProfileView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: Literal["tutor", "student"]
    display_name: str
    has_photo: bool
    name: str | None
    timezone: str | None


class Receipt(BaseModel):
    action: str
    result_id: UUID


class SecurityEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class ConfirmEmailChange(SecurityEmail):
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class StartEmailChange(SecurityEmail):
    current_password: SecretStr = Field(min_length=1, max_length=128)


class PasswordFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr = Field(min_length=10, max_length=128)
    password_confirmation: SecretStr = Field(min_length=1, max_length=128)

    def command(self) -> NewPassword:
        return NewPassword(
            self.password.get_secret_value(), self.password_confirmation.get_secret_value()
        )


class ConfirmPasswordReset(PasswordFields):
    email: EmailStr
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class ChangePassword(PasswordFields):
    current_password: SecretStr = Field(min_length=1, max_length=128)


class CloseAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(min_length=1, max_length=128)


class SecurityMessage(BaseModel):
    message: str


class SecurityCodeSent(SecurityMessage):
    retry_after: int
