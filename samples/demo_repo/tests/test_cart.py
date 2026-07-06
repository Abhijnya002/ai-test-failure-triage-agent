"""Tests that produce the sample failure log (they fail on purpose)."""

import time

import pytest

from src.cart import Cart, payment_endpoint


def test_total_with_tax():
    cart = Cart()
    cart.add("mug", 10.00)
    assert cart.total() == 10.80


def test_checkout_uses_configured_gateway():
    assert payment_endpoint().startswith("https://")


def test_background_worker_drains_queue():
    queue = [1, 2, 3]
    time.sleep(0.05)  # fixed sleep instead of polling — flakes under CI load
    assert queue == []


def test_loads_price_fixture():
    with open("tests/fixtures/prices.json") as handle:
        assert handle.read()


@pytest.mark.parametrize("qty", [1, 2])
def test_subtotal_scales(qty):
    cart = Cart()
    cart.add("mug", 10.00, qty)
    assert cart.subtotal() == 10.00 * qty
