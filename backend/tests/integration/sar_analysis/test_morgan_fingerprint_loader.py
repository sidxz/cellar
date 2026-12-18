"""MorganFingerprintLoader — the workspace is the loader's own check.

The ids reaching this loader are not always workspace-scoped already: the
``molecule_ids`` path of ``/sar/umap-cluster`` and ``/sar/clusters`` takes them
straight from the request body.
"""

from __future__ import annotations

import uuid

import pytest
from rdkit import Chem
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from cellar.infrastructure.persistence.sqlalchemy.chemical_registration.models import (
    MoleculeModel,
)
from cellar.infrastructure.rdkit.fingerprints.morgan import MorganAlgorithm
from cellar.infrastructure.sar_analysis.morgan_fingerprint_loader import (
    MorganFingerprintLoader,
)

_morgan = MorganAlgorithm()


def _molecule(workspace_id: uuid.UUID, smiles: str, *, with_fp: bool = True) -> MoleculeModel:
    mol = Chem.MolFromSmiles(smiles)
    assert mol is not None, smiles
    return MoleculeModel(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        registration_number=f"CV-{uuid.uuid4().hex[:8]}",
        name=f"fp-loader-{uuid.uuid4().hex[:6]}",
        molecule_type="small_molecule",
        smiles=smiles,
        inchi_key=Chem.InchiToInchiKey(Chem.MolToInchi(mol)),
        fp_morgan=_morgan.compute_bytes(mol) if with_fp else None,
        structure_status="disclosed",
        registration_status="approved",
        synthesis_status="virtual",
        lifecycle_stage="active",
        version=1,
    )


async def _save(
    session_factory: async_sessionmaker[AsyncSession], *molecules: MoleculeModel
) -> None:
    async with session_factory() as session, session.begin():
        session.add_all(list(molecules))


@pytest.mark.asyncio
async def test_a_molecule_from_another_workspace_is_not_loaded(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Naming a foreign id must not return its fingerprint.

    The caller collects what came back as its own set and the rest as
    ``skipped_molecule_ids``, so a foreign molecule simply is not there.
    """
    mine = uuid.uuid4()
    theirs = uuid.uuid4()
    my_mol = _molecule(mine, "Cc1ccc2ncc(C(=O)O)c(N)c2c1")
    their_mol = _molecule(theirs, "COc1ccc2ncc(C(=O)O)c(N)c2c1")
    await _save(session_factory, my_mol, their_mol)

    loader = MorganFingerprintLoader(session_factory=session_factory)
    loaded = await loader.load_morgan([my_mol.id, their_mol.id], workspace_id=mine)

    assert set(loaded) == {my_mol.id}


@pytest.mark.asyncio
async def test_a_molecule_without_a_fingerprint_is_left_out(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id = uuid.uuid4()
    with_fp = _molecule(workspace_id, "Clc1ccc2ncc(C(=O)O)c(NC)c2c1")
    without_fp = _molecule(workspace_id, "CCCCCCCCCCCCCCCC(=O)O", with_fp=False)
    await _save(session_factory, with_fp, without_fp)

    loader = MorganFingerprintLoader(session_factory=session_factory)
    loaded = await loader.load_morgan([with_fp.id, without_fp.id], workspace_id=workspace_id)

    assert set(loaded) == {with_fp.id}
    assert loaded[with_fp.id].GetNumBits() == 2048
