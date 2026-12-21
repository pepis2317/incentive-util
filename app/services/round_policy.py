from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal(1)


def round_nearest_int(num: Decimal):
    return num.quantize(CENT, rounding=ROUND_HALF_UP)
