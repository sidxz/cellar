"""ButinaClusterer unit tests — cluster count varies with threshold, medoid picked."""

from __future__ import annotations

from rdkit import Chem, DataStructs
from rdkit.Chem import AllChem

from cellar.infrastructure.rdkit.butina_clusterer import ButinaClusterer


def _ecfp4(smiles: str):
    mol = Chem.MolFromSmiles(smiles)
    return AllChem.GetMorganFingerprintAsBitVect(mol, radius=2, nBits=2048)


ALCOHOLS = ["CCCCCCCCCCCCO", "CCCCCCCCCCCCCO", "CCCCCCCCCCCCCCO"]
NAPHTHOIC_ACIDS = ["O=C(O)c1ccc2ccccc2c1", "O=C(O)c1ccc2ccccc2c1C", "O=C(O)c1ccc2ccccc2c1Cl"]


def test_butina_groups_similar_compounds() -> None:
    fps = [_ecfp4(s) for s in ALCOHOLS + NAPHTHOIC_ACIDS]
    clusters, medoids = ButinaClusterer(threshold=0.7).cluster(fps)
    alcohols, acids = set(clusters[:3]), set(clusters[3:])
    assert len(alcohols) == 1 and len(acids) == 1 and alcohols != acids
    assert sorted(clusters[m] for m in medoids) == [0, 1]


def test_tighter_threshold_splits_the_looser_family() -> None:
    # The parent acid is 0.61 Tanimoto distance from its methyl/chloro analogs.
    fps = [_ecfp4(s) for s in ALCOHOLS + NAPHTHOIC_ACIDS]
    clusters, medoids = ButinaClusterer().cluster(fps, threshold=0.4)
    assert len(set(clusters[:3])) == 1
    assert clusters[3] != clusters[4] == clusters[5]
    assert len(medoids) == 3


#: Four benzoic acids: the parent and three single-substituent analogs. At 0.6
#: the methyl and chloro analogs each have three near neighbours and the parent
#: only two, so "the first member" and "the centroid" are different compounds.
BENZOIC_ACIDS = [
    "O=C(O)c1ccccc1",
    "O=C(O)c1ccccc1C",
    "O=C(O)c1ccccc1Cl",
    "O=C(O)c1ccccc1OC",
]


def test_the_medoid_is_the_best_connected_member_not_the_first() -> None:
    """RDKit's cluster centroid is the member with the most near neighbours.

    Callers show this compound to a chemist as the one that stands for the
    series, so it must not degrade into "whichever member came first". This
    pins the property rather than an index, so it still holds if RDKit
    reorders clusters — and fails if index 0 stops being the centroid.
    """
    threshold = 0.6
    fps = [_ecfp4(s) for s in BENZOIC_ACIDS]

    clusters, medoids = ButinaClusterer(threshold=threshold).cluster(fps)

    def neighbours(i: int, members: list[int]) -> int:
        return sum(
            1
            for j in members
            if j != i and 1.0 - DataStructs.TanimotoSimilarity(fps[i], fps[j]) < threshold
        )

    assert len(medoids) == len(set(clusters))
    for medoid in medoids:
        members = [i for i, c in enumerate(clusters) if c == clusters[medoid]]
        best = max(neighbours(i, members) for i in members)
        assert neighbours(medoid, members) == best

    # Guard the guard: the set must be one where a lazier pick would be wrong,
    # or the assertion above would hold for any implementation.
    single_cluster = [i for i, c in enumerate(clusters) if c == clusters[medoids[0]]]
    assert neighbours(single_cluster[0], single_cluster) < max(
        neighbours(i, single_cluster) for i in single_cluster
    )
