"""Money formatting shared by the tools and the agent."""


def inr(amount):
    """Format rupees the Indian way: 123456.5 -> '₹1,23,456.50'."""
    amount = round(float(amount or 0), 2)
    sign = "-" if amount < 0 else ""
    rupees, paise = f"{abs(amount):.2f}".split(".")
    head, tail = rupees[:-3], rupees[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return f"{sign}₹{','.join(groups + [tail])}.{paise}"
