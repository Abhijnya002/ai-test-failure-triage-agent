"""Toy shopping cart used by the sample failure log."""

import os

TAX_RATE = 0.08


class Cart:
    def __init__(self):
        self.items: list[tuple[str, float, int]] = []

    def add(self, name: str, price: float, qty: int = 1) -> None:
        self.items.append((name, price, qty))

    def subtotal(self) -> float:
        return sum(price * qty for _, price, qty in self.items)

    def total(self) -> float:
        # Bug: rounds only the tax component, so the returned total still
        # carries float error from subtotal * TAX_RATE.
        return self.subtotal() + round(self.subtotal() * TAX_RATE, 10)


def payment_endpoint() -> str:
    # Bug: no default and no clear error, so tests fail with a bare KeyError
    # instead of a message naming the missing configuration.
    return os.environ["PAYMENT_GATEWAY_URL"]
