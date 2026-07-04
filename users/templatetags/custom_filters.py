from django import template

register = template.Library()

@register.filter
def get_item(dictionary, key):
    """Permet d'accéder à un dictionnaire par clé dans un template."""
    if dictionary is None:
        return None
    return dictionary.get(key)

@register.filter
def mult(value, arg):
    """Multiplie deux valeurs — pour afficher quantité × prix."""
    try:
        return int(value) * int(arg)
    except (ValueError, TypeError):
        return 0