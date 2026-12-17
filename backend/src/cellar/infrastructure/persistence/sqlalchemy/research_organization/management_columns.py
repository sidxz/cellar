"""The managed_by / managed_url / managed_label columns a managed record (campaign,
collection) is stored in: all three set, or none."""

from __future__ import annotations

from cellar.domain.research_organization.management import Management


def management_from_columns(
    managed_by: str | None, url: str | None, label: str | None
) -> Management | None:
    if managed_by is None or url is None or label is None:
        return None
    return Management(managed_by=managed_by, url=url, label=label)


def management_columns(management: Management | None) -> dict[str, str | None]:
    return {
        "managed_by": management.managed_by if management else None,
        "managed_url": management.url if management else None,
        "managed_label": management.label if management else None,
    }
