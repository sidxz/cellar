"""Tests for DataSource aggregate."""

import uuid

import pytest

from cellar.domain.shared.errors import ValidationError
from cellar.domain.workspace_config.data_source import DataSource


class TestCreateBatchOnDuplicate:
    def test_defaults_to_false_when_key_absent(self) -> None:
        ds = DataSource(
            workspace_id=uuid.uuid4(),
            name="CDD Vault",
            source_type="cdd_vault",
            config={},
            created_by=uuid.uuid4(),
        )
        assert ds.create_batch_on_duplicate is False

    def test_returns_true_when_configured(self) -> None:
        ds = DataSource(
            workspace_id=uuid.uuid4(),
            name="CDD Vault",
            source_type="cdd_vault",
            config={"create_batch_on_duplicate": True},
            created_by=uuid.uuid4(),
        )
        assert ds.create_batch_on_duplicate is True

    def test_returns_false_when_explicitly_false_alongside_other_keys(self) -> None:
        ds = DataSource(
            workspace_id=uuid.uuid4(),
            name="CDD Vault",
            source_type="cdd_vault",
            config={"create_batch_on_duplicate": False, "vault_id": "12345"},
            created_by=uuid.uuid4(),
        )
        assert ds.create_batch_on_duplicate is False


class TestApiKeyName:
    """The key name is looked up in the key store, so it follows the API key's own rule."""

    def _source(self, api_key_name: str | None) -> DataSource:
        return DataSource.create(
            workspace_id=uuid.uuid4(),
            name="Vault",
            source_type="custom",
            api_key_name=api_key_name,
            created_by=uuid.uuid4(),
        )

    def test_a_plain_name_is_kept_without_spaces_around_it(self) -> None:
        assert self._source(" cdd-key ").api_key_name == "cdd-key"

    @pytest.mark.parametrize("name", [None, "", "  "])
    def test_no_name_means_no_key(self, name: str | None) -> None:
        assert self._source(name).api_key_name is None

    def test_a_path_is_refused_on_create(self) -> None:
        with pytest.raises(ValidationError, match="letters, numbers, hyphens and underscores"):
            self._source("x/../other")

    def test_a_path_is_refused_on_update(self) -> None:
        ds = self._source("cdd_vault")
        with pytest.raises(ValidationError, match="letters, numbers, hyphens and underscores"):
            ds.update(api_key_name="x/../other")
        assert ds.api_key_name == "cdd_vault"

    @pytest.mark.parametrize("name", [None, "", "  "])
    def test_update_can_still_clear_the_key(self, name: str | None) -> None:
        ds = self._source("cdd_vault")
        ds.update(api_key_name=name)
        assert ds.api_key_name is None
