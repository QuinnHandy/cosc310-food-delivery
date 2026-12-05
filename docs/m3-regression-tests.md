# Milestone 3 Regression Tests

Tracking issue: #181

This document records defects discovered during Milestone 3 development, integration and review. Each defect is linked to its corrective pull request and automated regression coverage.

## Regression 1 – Misleading checkout failure

- Issue: #164
- Fix: PR #212
- Defect: Checkout returned HTTP 500 when closing the cart failed, even though the order had already been saved.
- Correction: Return the successfully placed order with HTTP 201 and an `X-Cart-Warning: not-closed` header.
- Regression file: `tests/test_checkout_save_failures.py`
- Regression tests:
  - `test_cart_close_failure_still_returns_201_and_the_placed_order`
  - `test_order_is_listed_even_though_the_cart_was_not_closed`
  - `test_order_save_failure_leaves_the_cart_unchanged_and_lists_no_order`
- Status: Merged.

## Regression 2 – Unauthorized order status disclosure

- Issues: #147, #148
- Fix: PR #214
- Defect: Checking the order transition before checking ownership could disclose another customer's order status through a conflict response.
- Correction: Validate ownership before evaluating the requested transition.
- Regression file: `tests/test_order_status_api.py`
- Regression tests:
  - `test_bob_cancelling_alices_delivered_order_is_403_not_409`
  - `test_owner_of_another_restaurant_gets_403_not_409_on_a_delivered_order`
- Status: Merged.

## Regression 3 – Lost concurrent writes

- Issue: #166
- Fixes: PR #214 and PR #230
- Defect: Concurrent read-modify-write operations could overwrite one another's changes. Before locking was introduced, concurrent order creation retained only one or two of 25 orders in the trials reported in PR #214.
- Correction: Hold shared per-file re-entrant locks throughout read-modify-write operations.
- Regression file: `tests/test_json_store_locking.py`
- Regression tests:
  - `test_concurrent_adds_lose_no_orders`
  - `test_two_owners_racing_to_accept_the_same_order_only_one_wins`
- Additional coverage: `tests/test_concurrent_repository_writes.py` in PR #230.
- Status: Initial order locking merged; extended repository locking tracked in PR #230.

## Regression 4 – Delivery writes before order validation

- Issue: #165
- Fix: PR #227
- Defect: Delivery updates were persisted before validating the associated order transition, requiring an unnecessary compensating write when validation failed.
- Correction: Validate both transitions before performing any persistence operations.
- Regression file: `tests/test_delivery_service.py`
- Regression test:
  - `test_invalid_order_transition_is_rejected_before_any_write`
- Status: Merged.

## Regression 5 – Unexpected request fields silently ignored

- Issue: #169
- Fix: PR #223
- Defect: Request bodies accepted unexpected fields, such as client-supplied cart prices, without reporting an error.
- Correction: Configure request schemas to reject additional fields with HTTP 422.
- Regression files and tests:
  - `tests/test_unknown_request_fields.py`: `test_unknown_request_field_is_rejected`
  - `tests/test_unknown_request_fields.py`: `test_openapi_forbids_extra_request_fields`
  - `tests/test_cart_api.py`: `test_client_cannot_send_a_price`
  - `tests/test_menu_item_management.py`: `test_patch_cannot_deactivate_an_item`
  - `tests/test_deliveries_api.py`: `test_driver_assignment_rejects_extra_fields`
  - `tests/test_deliveries_api.py`: `test_delivery_status_rejects_extra_fields`
- Status: Merged.

## Regression 6 – Docker startup wait failure

- Fix: PR #214
- Defect: When curl encountered a connection refusal during startup, the response file was not created, causing the startup wait loop to terminate prematurely.
- Correction: Initialize the response file before each request.
- Regression coverage: `scripts/dry-run-release.sh` and the `docker-dry-run` CI job.
- Status: Fix merged. Automated deployment checks provide coverage.

## Verification

The application regression tests use isolated temporary persistence files rather than modifying committed demonstration data.

Run the complete regression suite using:

```bash
python -m pytest -q
```

The Docker dry-run job separately verifies deployment from exported container images.

All identified regression fixes must be included in the final assessed release. Any additional defects discovered during final integration must be recorded with their corresponding issues, fixes and regression tests.