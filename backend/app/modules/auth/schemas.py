from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _validate_iin(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if len(value) != 12 or not value.isdigit():
        raise ValueError("IIN must consist of exactly 12 digits")
    return value


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_ru: str
    name_kk: str
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)

    @classmethod
    def from_orm_role(cls, role) -> "RoleOut":
        return cls(
            id=role.id,
            code=role.code,
            name_ru=role.name_ru,
            name_kk=role.name_kk,
            description=role.description,
            permissions=sorted({p.code for p in role.permissions}),
        )


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    module: str
    description: str | None = None


class PermissionOverrideInput(BaseModel):
    permission_code: str
    effect: Literal["ALLOW", "DENY"]


class UserPermissionsUpdate(BaseModel):
    overrides: list[PermissionOverrideInput] = Field(default_factory=list)


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    iin: str | None = None
    phone: str | None = None
    telegram_linked: bool = False
    telegram_username: str | None = None
    preferred_lang: Literal["ru", "kk"] = "ru"
    is_active: bool
    roles: list[str]
    permissions: list[str]
    permission_overrides: dict[str, Literal["ALLOW", "DENY"]] = Field(default_factory=dict)
    last_login_at: datetime | None = None
    created_at: datetime

    @classmethod
    def from_orm_user(cls, user) -> "UserOut":
        return cls(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            iin=user.iin,
            phone=user.phone,
            telegram_linked=user.telegram_chat_id is not None,
            telegram_username=user.telegram_username,
            preferred_lang=user.preferred_lang,
            is_active=user.is_active,
            roles=user.get_role_codes(),
            permissions=user.get_permission_codes(),
            permission_overrides=user.get_permission_overrides_map(),
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserPreferencesUpdate(BaseModel):
    preferred_lang: Literal["ru", "kk"]


class TelegramLinkResponse(BaseModel):
    code: str
    expires_in_seconds: int


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    iin: str | None = None
    phone: str | None = Field(default=None, max_length=32)
    preferred_lang: Literal["ru", "kk"] = "ru"
    is_active: bool = True
    role_codes: list[str] = Field(min_length=1)

    @field_validator("iin")
    @classmethod
    def check_iin(cls, v: str | None) -> str | None:
        return _validate_iin(v)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    iin: str | None = None
    phone: str | None = Field(default=None, max_length=32)
    preferred_lang: Literal["ru", "kk"] | None = None
    is_active: bool | None = None
    role_codes: list[str] | None = Field(default=None, min_length=1)
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("iin")
    @classmethod
    def check_iin(cls, v: str | None) -> str | None:
        return _validate_iin(v)


class UserListResponse(BaseModel):
    items: list[UserOut]
    total: int
