from fastapi.testclient import TestClient

from app.core.config import PROJECT_ROOT
from app.main import app

client = TestClient(app)


def test_home_page_is_served():   # to check that FASTAPI returns html page
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Restaurants" in response.text


def test_static_scripts_are_served():  # the JavaScript files must be reachable at the URLs the pages use
    for path in ("/static/api.js", "/static/app.js", "/static/owner.js"):
        response = client.get(path)
        assert response.status_code == 200, path


def test_unknown_static_file_returns_404():  # failure case: missing file returns 404 instead of crashing
    response = client.get("/static/does-not-exist.js")
    assert response.status_code == 404


def test_home_page_has_search_controls():
    html = client.get("/").text
    assert 'id="search-name"' in html
    assert 'id="search-cuisine"' in html
    assert 'id="search-clear"' in html


def test_api_script_sends_search_filters_to_api():
    script = client.get("/static/api.js").text
    assert "/restaurants" in script
    assert 'params.set("name"' in script
    assert 'params.set("cuisine"' in script


def test_search_api_used_by_page_returns_empty_list_for_no_match():
    response = client.get("/restaurants", params={"name": "zzz-no-such-place"})
    assert response.status_code == 200
    assert response.json() == []


def test_owner_page_is_served():
    response = client.get("/owner")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'id="manage-form"' in response.text
    assert 'href="/"' in response.text  # link back to the customer page


def test_customer_page_links_to_owner_page_but_has_no_form():
    html = client.get("/").text
    assert 'href="/owner"' in html
    assert 'id="manage-form"' not in html


def test_api_script_uses_create_and_update_endpoints():
    script = client.get("/static/api.js").text
    assert 'request("POST", "/restaurants"' in script
    assert 'request("PATCH", `/restaurants/${id}`' in script


def test_api_script_sends_the_sign_in_token_with_changes():
    # tests/js/account.test.js checks the header is really sent on changes and not on reads.
    script = client.get("/static/api.js").text
    assert "Authorization: `Bearer ${token}`" in script
    assert "const headers = auth ? authHeaders() : {};" in script


# M3 pages (#172, #173, #174): each URL serves its page, which loads api.js and its own script,
# and the nginx config serves the same URL in the Docker release.
M3_PAGES = {
    "/restaurant-orders": ("restaurant-orders.js", 'id="ro-status"'),
    "/driver": ("driver.js", 'id="deliveries-list"'),
    "/admin": ("admin.js", 'id="reports"'),
}


def test_m3_pages_are_served_with_their_scripts():
    nginx = (PROJECT_ROOT / "docker" / "nginx.conf.template").read_text(encoding="utf-8")
    for path, (script, marker) in M3_PAGES.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert "text/html" in response.headers["content-type"]
        assert '<script src="/static/api.js"></script>' in response.text
        assert f'<script src="/static/{script}"></script>' in response.text
        assert marker in response.text
        assert client.get(f"/static/{script}").status_code == 200
        assert f"location = {path} " in nginx, path


def test_m3_pages_call_the_backend_only_through_api_js():
    for script, _ in M3_PAGES.values():
        source = (PROJECT_ROOT / "app" / "static" / script).read_text(encoding="utf-8")
        assert "fetch(" not in source, script
