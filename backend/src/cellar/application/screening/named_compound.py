"""The compound a file, label or layout names."""

from __future__ import annotations

import uuid

from cellar.domain.chemical_registration.molecule import Molecule
from cellar.domain.chemical_registration.repository import MoleculeRepository


async def find_named_compound(
    repo: MoleculeRepository, workspace_id: uuid.UUID, text: str
) -> Molecule | None:
    """By its registration number, else by any registered identifier (alias, external id).

    The registration number is not an identifier row, so ``find_by_identifier`` alone
    misses the compound's own number."""
    return await repo.find_by_registration_number(
        workspace_id, text
    ) or await repo.find_by_identifier(workspace_id, text)
