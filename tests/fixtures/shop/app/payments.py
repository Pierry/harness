def charge(card, amount):
    if amount <= 0:
        raise ValueError("amount")
    return {"card": card[-4:], "amount": amount}
