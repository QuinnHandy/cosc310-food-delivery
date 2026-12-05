"""docs/role-matrix.md against the real app (#168), on temporary data.

The table in docs/role-matrix.md is the one place that says which role may call which
endpoint. These tests read it and check the code does exactly that:

- every endpoint in the code is in the table, and every row is in the code;
- an endpoint is public in the table exactly when OpenAPI shows no bearer token for it;
- no token -> 401 on every protected endpoint;
- every role marked "No" -> 403, and a deactivated customer -> 403;
- every role marked "Yes" or "Own" is let past the role check;
- an owner is let through only for their own restaurant.

Seed users: admin 1, owner1 2 (restaurant 1), owner2 3 (restaurant 2), Alice 4,
Bob 5, Carol 6 (deactivated), driver1 7, driver2 8.
"""

from dataclasses import dataclass

import pytest

from app.core.config import PROJECT_ROOT
from app.main import app
from app_data_helpers import app_data  # noqa: F401  (pytest fixture)

MATRIX_FILE = PROJECT_ROOT / "docs" / "role-matrix.md"
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
COLUMNS = ("no_token", "admin", "restaurant_owner", "customer", "driver")
ROLES = COLUMNS[1:]
MARKS = {"Yes", "Own", "No"}

# The seeded user that stands in for each role.
CALLER = {
    "admin": "admin",
    "restaurant_owner": "owner1",  # owns restaurant 1
    "customer": "customer",
    "driver": "driver1",
}
# The role check runs before anything looks the record up, so these only need to be
# well-formed. Restaurant 1 is owner1's restaurant.
SAMPLE_PATH_VALUES = {
    "restaurant_id": 1,
    "item_id": 1,
    "customer_id": 4,
    "menu_item_id": 1,
    "order_id": 1,
    "delivery_id": 1,
}


@dataclass(frozen=True)
class Row:
    method: str
    path: str
    marks: dict

    @property
    def public(self) -> bool:
        return self.marks["no_token"] == "Yes"

    def allows(self, role: str) -> bool:
        return self.marks[role] in ("Yes", "Own")

    @property
    def id(self) -> str:
        return f"{self.method} {self.path}"


def read_matrix() -> list[Row]:
    rows = []
    for line in MATRIX_FILE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or cells[0] not in HTTP_METHODS:
            continue
        method, path, *marks = cells
        rows.append(Row(method, path.strip("`"), dict(zip(COLUMNS, marks, strict=True))))
    return rows


ROWS = read_matrix()
PROTECTED = [row for row in ROWS if not row.public]
RESTAURANT_SCOPED = [
    row for row in ROWS if "{restaurant_id}" in row.path and row.marks["restaurant_owner"] == "Own"
]


def call(app_data, row: Row, who: str | None = None):
    headers = app_data.headers[who] if who else {}
    url = row.path.format(**SAMPLE_PATH_VALUES)
    return app_data.client.request(row.method, url, headers=headers, json={})


def ids(rows):
    return [row.id for row in rows]


# ---- the table is complete and matches the code ----


def test_the_table_is_well_formed():
    assert ROWS, "no rows found in docs/role-matrix.md"
    assert len({(row.method, row.path) for row in ROWS}) == len(ROWS), "a row is listed twice"
    for row in ROWS:
        assert set(row.marks) == set(COLUMNS)
        assert set(row.marks.values()) <= MARKS, row.id
        if row.public:
            assert set(row.marks.values()) == {"Yes"}, f"{row.id}: public means every role too"


def test_every_endpoint_in_the_code_is_in_the_table_and_back():
    in_code = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    in_table = {(row.method, row.path) for row in ROWS}
    assert in_code - in_table == set(), "endpoints missing from docs/role-matrix.md"
    assert in_table - in_code == set(), "rows in docs/role-matrix.md that the code does not have"


@pytest.mark.parametrize("row", ROWS, ids=ids(ROWS))
def test_public_in_the_table_means_no_bearer_token_in_openapi(row):
    operation = app.openapi()["paths"][row.path][row.method.lower()]
    assert ("security" in operation) == (not row.public)


# ---- 401: no token ----


@pytest.mark.parametrize("row", PROTECTED, ids=ids(PROTECTED))
def test_no_token_is_401(app_data, row):
    response = call(app_data, row)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("row", PROTECTED, ids=ids(PROTECTED))
def test_a_bad_token_is_401(app_data, row):
    url = row.path.format(**SAMPLE_PATH_VALUES)
    response = app_data.client.request(
        row.method, url, headers={"Authorization": "Bearer nope"}, json={}
    )
    assert response.status_code == 401


PUBLIC = [row for row in ROWS if row.public]


@pytest.mark.parametrize("row", PUBLIC, ids=ids(PUBLIC))
def test_public_endpoints_need_no_token(app_data, row):
    assert call(app_data, row).status_code not in (401, 403)


# ---- 403: the wrong role ----

WRONG_ROLE = [(row, role) for row in PROTECTED for role in ROLES if not row.allows(role)]


@pytest.mark.parametrize(
    "row, role", WRONG_ROLE, ids=[f"{row.id} as {role}" for row, role in WRONG_ROLE]
)
def test_a_wrong_role_is_403(app_data, row, role):
    response = call(app_data, row, CALLER[role])
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


# A deactivated account is refused even where its role would be allowed.
DEACTIVATED = [row for row in PROTECTED if row.allows("customer") and not row.allows("driver")]


@pytest.mark.parametrize("row", DEACTIVATED, ids=ids(DEACTIVATED))
def test_a_deactivated_customer_is_403(app_data, row):
    response = call(app_data, row, "deactivated")
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


# ---- the allowed roles get past the role check ----

ALLOWED = [(row, role) for row in PROTECTED for role in ROLES if row.allows(role)]


@pytest.mark.parametrize(
    "row, role", ALLOWED, ids=[f"{row.id} as {role}" for row, role in ALLOWED]
)
def test_an_allowed_role_is_not_turned_away(app_data, row, role):
    response = call(app_data, row, CALLER[role])
    assert response.status_code != 401
    if row.marks[role] == "Yes":
        assert response.status_code != 403


# ---- owners: their own restaurant only ----


@pytest.mark.parametrize("row", RESTAURANT_SCOPED, ids=ids(RESTAURANT_SCOPED))
def test_an_owner_passes_for_their_own_restaurant_only(app_data, row):
    assert call(app_data, row, "owner1").status_code not in (401, 403)
    other = call(app_data, row, "owner2")
    assert other.status_code == 403
    assert other.json()["code"] == "forbidden"
