import pytest

from app.main import app

SCHEMA = app.openapi()
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}

OPERATIONS = [
    (method.upper(), path, operation)
    for path, item in SCHEMA["paths"].items()
    for method, operation in item.items()
    if method in HTTP_METHODS
]

# Every route that looks up a restaurant by ID and can therefore return 404.
RESTAURANT_ID_ROUTES = [
    ("get", "/restaurants/{restaurant_id}"),
    ("patch", "/restaurants/{restaurant_id}"),
    ("get", "/restaurants/{restaurant_id}/menu"),
    ("post", "/restaurants/{restaurant_id}/menu"),
    ("patch", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
    ("delete", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
]


def operation_id(param):
    return f"{param[0]} {param[1]}" if isinstance(param, tuple) else None


def test_all_endpoints_are_documented():
    documented = {(method, path) for method, path, _ in OPERATIONS}
    assert documented == {
        ("GET", "/health"),
        ("GET", "/restaurants"),
        ("POST", "/restaurants"),
        ("GET", "/restaurants/{restaurant_id}"),
        ("PATCH", "/restaurants/{restaurant_id}"),
        ("GET", "/restaurants/{restaurant_id}/menu"),
        ("POST", "/restaurants/{restaurant_id}/menu"),
        ("PATCH", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
        ("DELETE", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
        ("POST", "/auth/login"),
        ("POST", "/auth/logout"),
        ("POST", "/customers"),
        ("GET", "/customers/me"),
        ("PATCH", "/customers/me"),
        ("POST", "/customers/me/deactivate"),
        ("GET", "/customers/{customer_id}"),
        ("POST", "/customers/{customer_id}/deactivate"),
        ("GET", "/cart"),
        ("POST", "/cart/items"),
        ("DELETE", "/cart/items"),
        ("PATCH", "/cart/items/{menu_item_id}"),
        ("DELETE", "/cart/items/{menu_item_id}"),
        ("POST", "/checkout"),
        ("GET", "/customers/me/orders"),
        ("GET", "/customers/{customer_id}/orders"),
        ("GET", "/orders/{order_id}"),
        ("PATCH", "/orders/{order_id}/status"),
        ("POST", "/orders/{order_id}/cancel"),
        ("GET", "/restaurants/{restaurant_id}/orders"),
        ("POST", "/orders/{order_id}/delivery"),
        ("GET", "/orders/{order_id}/delivery"),
        ("GET", "/deliveries/me"),
        ("GET", "/deliveries/{delivery_id}"),
        ("PATCH", "/deliveries/{delivery_id}/driver"),
        ("PATCH", "/deliveries/{delivery_id}/status"),
        ("GET", "/reports/order-status-counts"),
        ("GET", "/reports/revenue-by-restaurant"),
        ("GET", "/reports/top-items"),
    }


# The web pages are not API endpoints, so they are hidden from /docs.
@pytest.mark.parametrize("path", ["/", "/owner", "/account", "/orders"])
def test_frontend_pages_are_hidden_from_docs(path):
    assert path not in SCHEMA["paths"]


@pytest.mark.parametrize("method, path, operation", OPERATIONS, ids=[f"{m} {p}" for m, p, _ in OPERATIONS])
def test_every_operation_has_summary_and_description(method, path, operation):
    assert operation.get("summary", "").strip()
    assert operation.get("description", "").strip()


@pytest.mark.parametrize("method, path, operation", OPERATIONS, ids=[f"{m} {p}" for m, p, _ in OPERATIONS])
def test_every_operation_documents_a_success_response_model(method, path, operation):
    success = next(code for code in operation["responses"] if code.startswith("2"))
    if success == "204":  # "No Content" has no body, so there is no response model to document
        assert "content" not in operation["responses"][success]
        return
    assert "schema" in operation["responses"][success]["content"]["application/json"]


@pytest.mark.parametrize("method, path, operation", OPERATIONS, ids=[f"{m} {p}" for m, p, _ in OPERATIONS])
def test_every_parameter_has_a_description(method, path, operation):
    for parameter in operation.get("parameters", []):
        assert parameter.get("description", "").strip(), parameter["name"]


@pytest.mark.parametrize("method, path", RESTAURANT_ID_ROUTES, ids=operation_id)
def test_restaurant_id_routes_document_404(method, path):
    not_found = SCHEMA["paths"][path][method]["responses"]["404"]
    assert not_found["description"]
    assert not_found["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}


@pytest.mark.parametrize("method, path", RESTAURANT_ID_ROUTES, ids=operation_id)
def test_restaurant_id_routes_document_422(method, path):
    assert "422" in SCHEMA["paths"][path][method]["responses"]


@pytest.mark.parametrize("method, path, operation", OPERATIONS, ids=[f"{m} {p}" for m, p, _ in OPERATIONS])
def test_data_routes_document_500(method, path, operation):
    if path == "/health":
        assert "500" not in operation["responses"]
    else:
        assert operation["responses"]["500"]["description"]


def test_health_documents_no_error_responses():
    responses = SCHEMA["paths"]["/health"]["get"]["responses"]
    assert set(responses) == {"200"}


def test_create_routes_document_201():
    assert "201" in SCHEMA["paths"]["/restaurants"]["post"]["responses"]
    assert "201" in SCHEMA["paths"]["/restaurants/{restaurant_id}/menu"]["post"]["responses"]


def test_auth_routes_document_their_errors():
    login = SCHEMA["paths"]["/auth/login"]["post"]["responses"]
    logout = SCHEMA["paths"]["/auth/logout"]["post"]["responses"]
    assert {"200", "401", "403", "422", "500"} <= set(login)
    assert {"200", "401", "500"} <= set(logout)


# Logout shows the padlock in /docs, so "Authorize" sends the token with it.
def test_logout_documents_bearer_security():
    assert SCHEMA["paths"]["/auth/logout"]["post"]["security"] == [{"HTTPBearer": []}]
    assert SCHEMA["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert "security" not in SCHEMA["paths"]["/auth/login"]["post"]


# Every field of the request and response models should explain itself in /docs.
@pytest.mark.parametrize("name", [
    "Restaurant", "RestaurantCreate", "RestaurantUpdate",
    "MenuItem", "MenuItemCreate", "MenuResponse", "MenuItemResponse",
    "ErrorResponse", "HealthResponse",
    "LoginRequest", "LoginResponse", "MessageResponse",
])
def test_schema_fields_have_descriptions(name):
    for field, spec in SCHEMA["components"]["schemas"][name]["properties"].items():
        assert spec.get("description", "").strip(), f"{name}.{field}"


# Routes that change a restaurant or its menu: they need a token (401) and the right user (403).
PROTECTED_ROUTES = [
    ("post", "/restaurants"),
    ("patch", "/restaurants/{restaurant_id}"),
    ("post", "/restaurants/{restaurant_id}/menu"),
    ("patch", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
    ("delete", "/restaurants/{restaurant_id}/menu/items/{item_id}"),
]
PUBLIC_ROUTES = [
    ("get", "/restaurants"),
    ("get", "/restaurants/{restaurant_id}"),
    ("get", "/restaurants/{restaurant_id}/menu"),
]


@pytest.mark.parametrize("method, path", PROTECTED_ROUTES, ids=operation_id)
def test_protected_routes_document_401_403_and_bearer_security(method, path):
    operation = SCHEMA["paths"][path][method]
    for status in ("401", "403"):
        response = operation["responses"][status]
        assert response["description"]
        assert response["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }
    assert operation["security"] == [{"HTTPBearer": []}]


@pytest.mark.parametrize("method, path", PUBLIC_ROUTES, ids=operation_id)
def test_public_routes_need_no_token(method, path):
    operation = SCHEMA["paths"][path][method]
    assert "security" not in operation
    assert not {"401", "403"} & set(operation["responses"])


# M2 endpoints must document their expected HTTP error responses.
@pytest.mark.parametrize(
    "method,path,expected",
    [
        ("post", "/customers", {"409", "422", "500"}),
        ("get", "/customers/me", {"401", "403", "500"}),
        ("patch", "/customers/me", {"401", "403", "422", "500"}),
        ("get", "/customers/{customer_id}", {"401", "403", "404", "422", "500"}),
        ("get", "/cart", {"401", "403", "500"}),
        ("post", "/cart/items", {"401", "403", "404", "409", "422", "500"}),
        ("patch", "/cart/items/{menu_item_id}", {"401", "403", "404", "422", "500"}),
        ("post", "/checkout", {"401", "403", "409", "422", "500"}),
        ("get", "/customers/me/orders", {"401", "403", "500"}),
        ("get", "/customers/{customer_id}/orders", {"401", "403", "404", "422", "500"}),
        ("get", "/orders/{order_id}", {"401", "403", "404", "422", "500"}),
        ("get", "/restaurants/{restaurant_id}/orders", {"401", "403", "404", "422", "500"}),
        ("patch", "/orders/{order_id}/status", {"401", "403", "404", "409", "422", "500"}),
        ("post", "/orders/{order_id}/cancel", {"401", "403", "404", "409", "500"}),
        ("post", "/orders/{order_id}/delivery", {"201", "401", "403", "404", "409", "422", "500"}),
        ("get", "/orders/{order_id}/delivery", {"401", "403", "404", "422", "500"}),
        ("get", "/deliveries/me", {"401", "403", "500"}),
        ("get", "/deliveries/{delivery_id}", {"401", "403", "404", "422", "500"}),
        ("patch", "/deliveries/{delivery_id}/driver", {"401", "403", "404", "409", "422", "500"}),
        ("patch", "/deliveries/{delivery_id}/status", {"401", "403", "404", "409", "422", "500"}),
        ("get", "/reports/order-status-counts", {"401", "403", "500"}),
        ("get", "/reports/revenue-by-restaurant", {"401", "403", "500"}),
        ("get", "/reports/top-items", {"401", "403", "422", "500"}),
    ],
)
def test_m2_endpoints_document_expected_errors(method, path, expected):
    responses = SCHEMA["paths"][path][method]["responses"]
    assert expected <= set(responses)


# Domain errors must use the standardized error response model.
@pytest.mark.parametrize("method,path,operation", OPERATIONS)
def test_domain_errors_use_standard_response_model(method, path, operation):
    for status, response in operation["responses"].items():
        if status not in {"401", "403", "404", "409", "500"}:
            continue

        assert response["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }


# New M2 models must document their fields in Swagger.
@pytest.mark.parametrize(
    "name",
    [
        "CustomerCreate",
        "CustomerUpdate",
        "CustomerResponse",
        "CartItemAdd",
        "CartItemUpdate",
        "CartResponse",
        "CartLineResponse",
        "Order",
        "OrderLine",
        "OrderStatusCounts",
        "MenuItemUpdate",
        "Delivery",
        "DriverAssignment",
        "DeliveryStatusUpdate",
    ],
)
def test_m2_schema_fields_have_descriptions(name):
    properties = SCHEMA["components"]["schemas"][name]["properties"]
    for field, spec in properties.items():
        assert spec.get("description", "").strip(), f"{name}.{field}"
