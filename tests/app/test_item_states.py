"""What the list of items claims must have something behind it."""

from finbuzz.capabilities import catalogue
from finbuzz.services.registry import by_service


def test_an_item_that_is_called_built_has_a_service() -> None:
    services = by_service()
    carried = {i for held in services.values() for c in held for i in c.items}
    claimed = {i.key for i in catalogue.items().values() if i.status != "planned"}
    assert claimed <= carried, sorted(claimed - carried)
    assert claimed
