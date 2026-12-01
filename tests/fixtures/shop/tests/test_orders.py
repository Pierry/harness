from app.orders import checkout


def test_checkout():
    assert checkout([{"price": 2, "qty": 3}], "4242")["amount"] == 6
