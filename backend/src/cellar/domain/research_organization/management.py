"""A record managed by another app in the realm (e.g. DAIKON makes one campaign per round, and
one evolution collection per hit assessment).

Only the managing app changes what it manages; anyone else is refused. This is not the campaign
lock or the collection freeze: those refuse everyone, a managed record only refuses callers that
are not its manager. Who the caller is comes from a verified realm token at the interface; the
domain only compares names.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar
from urllib.parse import urlparse

from cellar.domain.shared.errors import DataLockedError, ValidationError

MAX_NAME_LENGTH = 100


@dataclass(frozen=True)
class Management:
    """Which app manages the record, where it lives there, and what to call that app."""

    managed_by: str
    url: str
    label: str

    def __post_init__(self) -> None:
        for field, value in (("managed_by", self.managed_by), ("label", self.label)):
            if not value or not value.strip():
                raise ValidationError(f"The managing app's {field} must not be empty")
            if len(value) > MAX_NAME_LENGTH:
                raise ValidationError(
                    f"The managing app's {field} must be at most {MAX_NAME_LENGTH} characters"
                )
        parsed = urlparse(self.url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("The managing app's url must be an http(s) address")


class ManagedElsewhereError(DataLockedError):
    """A change to a managed record by someone other than the managing app.

    One subclass per kind of record: the class name is the 423 body's ``error``.
    """

    noun: ClassVar[str]

    def __init__(self, management: Management) -> None:
        self.management = management
        super().__init__(f"This {self.noun} is managed in {management.label}; change it there.")

    def body_extras(self) -> dict[str, Any]:
        return {
            "managed_by": self.management.managed_by,
            "managed_label": self.management.label,
            "managed_url": self.management.url,
        }


class CampaignManagedElsewhereError(ManagedElsewhereError):
    noun = "campaign"


class CollectionManagedElsewhereError(ManagedElsewhereError):
    noun = "collection"


def ensure_writable_by(
    management: Management | None,
    acting_service: str | None,
    refusal: type[ManagedElsewhereError],
) -> None:
    """Refuse a change unless the record is unmanaged or the caller manages it."""
    if management is not None and acting_service != management.managed_by:
        raise refusal(management)
