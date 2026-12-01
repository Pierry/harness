from app.payments import charge


def total(items):
    return sum(i["price"] * i["qty"] for i in items)


def checkout(cart, card):
    amount = total(cart)
    return charge(card, amount)


def legacy_export(cart):
    return ",".join(str(i) for i in cart)
