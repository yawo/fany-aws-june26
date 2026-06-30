"""Email template rendering (AGENTS_19 §2.7).

:class:`EmailTemplateRenderer` renders an org-scoped email template (custom or
platform default) with Jinja2. Custom templates override the platform defaults
per (organization_id, template_type); the renderer falls back to the default
when no custom row exists (AGENTS_19 §2.7 ``DEFAULT_TEMPLATES``).

The renderer is the single seam the notification / billing / invite flows
call when they need to send a branded email. It returns ``(subject, body)``
so the caller owns the transport (AGENTS_16 notifications / AGENTS_15 invite).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from jinja2 import Environment, StrictUndefined

from fany_branding.errors import UnknownTemplateTypeError
from fany_branding.models import EMAIL_TEMPLATE_TYPES, CustomEmailTemplate
from fany_branding.storage import BrandingStore

log = logging.getLogger("fany_branding.template_renderer")


#: Platform default templates (AGENTS_19 §2.7 ``DEFAULT_TEMPLATES``). One entry
#: per :data:`EMAIL_TEMPLATE_TYPES`; the renderer falls back to these when no
#: custom row exists for the (org, type) pair.
DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    "analysis_complete": {
        "subject": "Analysis Complete: {{ company_name }}",
        "body": (
            "<h2>Analysis Completed</h2>\n"
            "<p>Your analysis of {{ company_name }} is complete.</p>\n"
            "<p><strong>Signal:</strong> {{ signal }}</p>\n"
            '<p><a href="{{ analysis_url }}">View Analysis</a></p>\n'
        ),
    },
    "invite": {
        "subject": "You've been invited to {{ organization_name }}",
        "body": (
            "<h2>Welcome to {{ organization_name }}</h2>\n"
            "<p>{{ inviter_name }} has invited you to join Fany.</p>\n"
            '<p><a href="{{ invite_url }}">Accept Invitation</a></p>\n'
            "<p>This invitation expires in 7 days.</p>\n"
        ),
    },
    "alert": {
        "subject": "{{ alert_title }}",
        "body": (
            "<h2>{{ alert_title }}</h2>\n"
            "<p>{{ alert_message }}</p>\n"
            "{% if alert_url %}\n"
            '<p><a href="{{ alert_url }}">View Details</a></p>\n'
            "{% endif %}\n"
        ),
    },
    "password_reset": {
        "subject": "Reset your password",
        "body": (
            "<h2>Password Reset</h2>\n"
            "<p>Click the link below to reset your password:</p>\n"
            '<p><a href="{{ reset_url }}">Reset Password</a></p>\n'
            "<p>This link expires in 1 hour.</p>\n"
            "<p>If you didn't request this, ignore this email.</p>\n"
        ),
    },
}


#: Regex for ``{{ var }}`` interpolation (AGENTS_19 §2.7 ``extract_variables``).
_VAR_PATTERN = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def extract_variables(template: str) -> list[str]:
    """Return the distinct ``{{ var }}`` names referenced in ``template``.

    Variables are not validated at save time (AGENTS_19 §5 ``test_invalid_
    template_variable``: "Variables not validated at save, only at render");
    the list is informational for the portal's ``VariableList`` component.
    """
    return sorted(set(_VAR_PATTERN.findall(template)))


class EmailTemplateRenderer:
    """Render an org-scoped email template (custom or default) with Jinja2."""

    def __init__(self, store: BrandingStore) -> None:
        self._store = store
        # ``autoescape=True`` so the rendered HTML is safe by default; the
        # portal's ``TemplateEditor`` is the only writer of these templates
        # (admin-only surface).
        self._env = Environment(autoescape=True, undefined=StrictUndefined)

    @property
    def store(self) -> BrandingStore:
        return self._store

    def _resolve_templates(self, *, organization_id: str, template_type: str) -> tuple[str, str]:
        """Return ``(subject_template, body_template)`` for the (org, type).

        Falls back to the platform default when no custom row exists
        (AGENTS_19 §2.7).
        """
        if template_type not in EMAIL_TEMPLATE_TYPES:
            raise UnknownTemplateTypeError(template_type)
        custom: CustomEmailTemplate | None = self._store.get_email_template(
            organization_id=organization_id, template_type=template_type
        )
        if custom is not None:
            return custom.subject_template, custom.body_template
        default = DEFAULT_TEMPLATES[template_type]
        return default["subject"], default["body"]

    def render(
        self,
        *,
        template_type: str,
        organization_id: str,
        context: dict[str, Any],
    ) -> tuple[str, str]:
        """Render the template; return ``(subject, body_html)``.

        Undefined variables raise at render time (AGENTS_19 §5: "Variables not
        validated at save, only at render") so a typo surfaces the first time
        the template is sent, not silently.
        """
        subject_template, body_template = self._resolve_templates(
            organization_id=organization_id, template_type=template_type
        )
        subject = self._env.from_string(subject_template).render(**context)
        body = self._env.from_string(body_template).render(**context)
        return subject, body

    def preview(
        self,
        *,
        template_type: str,
        subject_template: str,
        body_template: str,
        sample_data: dict[str, Any],
    ) -> tuple[str, str]:
        """Render an unsaved template against sample data (AGENTS_19 §2.3).

        Used by ``POST /settings/email-templates/{type}/preview`` so the
        analyst can iterate on a template before saving it. Undefined variables
        render empty (preview is forgiving; send is strict) so a half-written
        template still previews.
        """
        if template_type not in EMAIL_TEMPLATE_TYPES:
            raise UnknownTemplateTypeError(template_type)
        env = Environment(autoescape=True)
        subject = env.from_string(subject_template).render(**sample_data)
        body = env.from_string(body_template).render(**sample_data)
        return subject, body

    def variables_for(self, *, organization_id: str, template_type: str) -> list[str]:
        """Return the variables referenced in the (org, type) template.

        Merges the subject + body variable sets so the portal's
        ``VariableList`` shows every variable the analyst must supply.
        """
        subject_template, body_template = self._resolve_templates(
            organization_id=organization_id, template_type=template_type
        )
        return sorted(
            set(extract_variables(subject_template)) | set(extract_variables(body_template))
        )


__all__ = ["DEFAULT_TEMPLATES", "EmailTemplateRenderer", "extract_variables"]
