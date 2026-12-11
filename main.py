"""Демо-проект: калькулятор скидок."""

def calculate_price(base: float, discount_percent: float) -> float:
    """Считает цену со скидкой и округляет до копеек."""
    if discount_percent > 90:
        raise ValueError("Скидка слишком большая")
    return round(base * (1 - discount_percent / 100), 2)
