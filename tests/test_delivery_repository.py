
"""Tests for delivery persistence and integrity (#152).

All repository writes use temporary JSON files.
No committed application data is modified.
"""

import json
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.core.errors import DataAccessError
from app.repositories.delivery_repository import (
    ActiveDeliveryExistsError,
    DeliveryNotFoundError,
    DeliveryRepository,
)
from app.schemas.delivery import Delivery, DeliveryStatus


ADDRESS = "123 Main St, Kelowna, BC"


@pytest.fixture
def delivery_file(tmp_path):
    """Return an isolated delivery data file."""
    return tmp_path / "deliveries.json"


@pytest.fixture
def repo(delivery_file):
    """Create a repository using temporary data."""
    return DeliveryRepository(delivery_file)


# A missing file should behave like an empty repository.
def test_missing_file_means_no_deliveries(repo):
    assert repo.list_all() == []
    assert repo.get_active_by_order_id(1) is None
    assert repo.list_by_driver(7) == []


# New deliveries receive server-generated IDs and timestamps.
def test_add_delivery(repo):
    delivery = repo.add(1, ADDRESS)

    assert delivery.id == 1
    assert delivery.order_id == 1
    assert delivery.driver_id is None
    assert delivery.status == DeliveryStatus.created
    assert delivery.delivery_address == ADDRESS
    assert delivery.created_at.utcoffset() == timedelta(0)
    assert delivery.updated_at == delivery.created_at


# Data and IDs must survive a repository restart.
def test_delivery_survives_restart(repo, delivery_file):
    created = repo.add(1, ADDRESS)

    restarted = DeliveryRepository(delivery_file)

    assert restarted.get_by_id(created.id) == created


def test_ids_remain_unique_after_restart(repo, delivery_file):
    first = repo.add(1, ADDRESS)

    restarted = DeliveryRepository(delivery_file)
    second = restarted.add(2, ADDRESS)

    assert first.id == 1
    assert second.id == 2
    assert restarted.get_by_id(1) == first


# Unknown IDs should raise the standard not-found domain error.
def test_unknown_delivery_raises(repo):
    with pytest.raises(DeliveryNotFoundError):
        repo.get_by_id(999)


# An order cannot have two active deliveries.
def test_duplicate_active_delivery_is_rejected(repo, delivery_file):
    repo.add(1, ADDRESS)
    before = delivery_file.read_bytes()

    with pytest.raises(ActiveDeliveryExistsError):
        repo.add(1, ADDRESS)

    assert delivery_file.read_bytes() == before


@pytest.mark.parametrize(
    "status",
    [
        DeliveryStatus.created,
        DeliveryStatus.assigned,
        DeliveryStatus.picked_up,
    ],
)
def test_get_active_delivery(repo, status):
    delivery = repo.add(1, ADDRESS)

    updated = repo.update(
        delivery.model_copy(update={"status": status})
    )

    assert repo.get_active_by_order_id(1) == updated


# Terminal deliveries must not appear as active.
@pytest.mark.parametrize(
    "status",
    [DeliveryStatus.delivered, DeliveryStatus.cancelled],
)
def test_terminal_delivery_is_not_active(repo, status):
    delivery = repo.add(1, ADDRESS)

    repo.update(
        delivery.model_copy(update={"status": status})
    )

    assert repo.get_active_by_order_id(1) is None


# Cancelled records remain stored and their IDs are not reused.
def test_cancelled_delivery_id_is_not_reused(repo):
    first = repo.add(1, ADDRESS)

    repo.update(
        first.model_copy(
            update={"status": DeliveryStatus.cancelled}
        )
    )

    second = repo.add(1, ADDRESS)

    assert second.id == 2
    assert repo.get_by_id(1).status == DeliveryStatus.cancelled


# Drivers should only receive records assigned to their ID.
def test_list_by_driver(repo):
    first = repo.add(1, ADDRESS)
    second = repo.add(2, ADDRESS)
    third = repo.add(3, ADDRESS)
    repo.add(4, ADDRESS)

    for delivery, driver_id in [
        (first, 7),
        (second, 8),
        (third, 7),
    ]:
        repo.update(
            delivery.model_copy(update={
                "driver_id": driver_id,
                "status": DeliveryStatus.assigned,
            })
        )

    assert [
        delivery.id for delivery in repo.list_by_driver(7)
    ] == [3, 1]

    assert [
        delivery.id for delivery in repo.list_by_driver(8)
    ] == [2]

    assert repo.list_by_driver(999) == []


# Updates must preserve the original order and address snapshot.
def test_update_preserves_original_fields(repo, delivery_file):
    original = repo.add(1, ADDRESS)

    changes = original.model_copy(update={
        "driver_id": 7,
        "status": DeliveryStatus.assigned,
        "order_id": 99,
        "delivery_address": "Different address",
    })

    updated = repo.update(changes)

    assert updated.id == original.id
    assert updated.order_id == original.order_id
    assert updated.delivery_address == ADDRESS
    assert updated.created_at == original.created_at
    assert updated.updated_at >= original.updated_at
    assert updated.driver_id == 7
    assert updated.status == DeliveryStatus.assigned

    # Changes must still exist after restarting the repository.
    restarted = DeliveryRepository(delivery_file)
    assert restarted.get_by_id(updated.id) == updated


def test_update_unknown_delivery_raises(repo):
    delivery = repo.add(1, ADDRESS)

    unknown = delivery.model_copy(update={"id": 999})

    with pytest.raises(DeliveryNotFoundError):
        repo.update(unknown)


# An update cannot introduce a second active delivery.
def test_update_rejects_duplicate_active_delivery(repo):
    first = repo.add(1, ADDRESS)

    cancelled = repo.update(
        first.model_copy(
            update={"status": DeliveryStatus.cancelled}
        )
    )

    repo.add(1, ADDRESS)

    with pytest.raises(ActiveDeliveryExistsError):
        repo.update(
            cancelled.model_copy(
                update={"status": DeliveryStatus.created}
            )
        )

    assert repo.get_by_id(first.id) == cancelled


# Corrupted JSON must produce a data-access error.
@pytest.mark.parametrize("content", ["not json", "{}"])
def test_invalid_file_raises(repo, delivery_file, content):
    delivery_file.write_text(content)

    with pytest.raises(DataAccessError):
        repo.list_all()


def test_duplicate_ids_in_file_raise(repo, delivery_file):
    delivery = repo.add(1, ADDRESS)
    record = delivery.model_dump(mode="json")

    delivery_file.write_text(
        json.dumps([record, record])
    )

    with pytest.raises(DataAccessError):
        repo.list_all()


def test_duplicate_active_orders_in_file_raise(repo, delivery_file):
    delivery = repo.add(1, ADDRESS)
    record = delivery.model_dump(mode="json")

    delivery_file.write_text(
        json.dumps([record, {**record, "id": 2}])
    )

    with pytest.raises(DataAccessError):
        repo.list_all()


# Invalid delivery statuses must be rejected by Pydantic.
def test_invalid_status_is_rejected(repo):
    delivery = repo.add(1, ADDRESS)

    with pytest.raises(ValidationError):
        Delivery.model_validate({
            **delivery.model_dump(),
            "status": "invalid_status",
        })


# Failed atomic writes must preserve the original file.
def test_failed_write_preserves_data(
    repo, delivery_file, monkeypatch
):
    repo.add(1, ADDRESS)
    before = delivery_file.read_bytes()

    def fail_replace(*args, **kwargs):
        raise OSError("Simulated write failure")

    monkeypatch.setattr(
        "app.repositories.json_store.os.replace",
        fail_replace,
    )

    with pytest.raises(DataAccessError):
        repo.add(2, ADDRESS)

    assert delivery_file.read_bytes() == before
    assert list(delivery_file.parent.glob("*.tmp")) == []
