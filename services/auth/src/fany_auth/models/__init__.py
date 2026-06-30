"""Pydantic models for the auth service (AGENTS_15 §2.2/§2.3/§2.4 + AGENTS_16)."""

from fany_auth.models.mfa import (
    MfaBackupRequest,
    MfaBackupResponse,
    MfaDisableRequest,
    MfaLoginRequest,
    MfaSetup,
    MfaVerifyRequest,
    MfaVerifyResponse,
    UserMfa,
)
from fany_auth.models.password import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from fany_auth.models.session import (
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    TokenPair,
    UserPublic,
)
from fany_auth.models.sso import (
    AttributeMapping,
    CreateSsoRequest,
    SsoConfigPayload,
    SsoConfiguration,
    SsoProviderType,
    SsoSessionResponse,
    UpdateSsoRequest,
)
from fany_auth.models.token import Claims, TokenSubject
from fany_auth.models.user import (
    AuthProvider,
    Role,
    User,
    UserCreate,
    UserStatus,
    UserUpdate,
)

__all__ = [
    "AttributeMapping",
    "AuthProvider",
    "ChangePasswordRequest",
    "Claims",
    "CreateSsoRequest",
    "ForgotPasswordRequest",
    "LoginRequest",
    "LoginResponse",
    "MfaBackupRequest",
    "MfaBackupResponse",
    "MfaDisableRequest",
    "MfaLoginRequest",
    "MfaSetup",
    "MfaVerifyRequest",
    "MfaVerifyResponse",
    "RefreshRequest",
    "RefreshResponse",
    "ResetPasswordRequest",
    "Role",
    "SsoConfiguration",
    "SsoConfigPayload",
    "SsoProviderType",
    "SsoSessionResponse",
    "TokenPair",
    "TokenSubject",
    "UpdateSsoRequest",
    "User",
    "UserCreate",
    "UserMfa",
    "UserPublic",
    "UserStatus",
    "UserUpdate",
]
