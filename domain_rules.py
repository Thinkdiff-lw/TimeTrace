"""Domain matching without treating the last two labels as a public suffix."""


def normalize_domain(value):
    return (value or "").strip().lower().rstrip(".")


def matching_rule(domain, rules):
    """Exact or closest parent match; a label boundary prevents lookalikes."""
    domain = normalize_domain(domain)
    normalized = {normalize_domain(rule): rule for rule in rules if rule}
    parts = domain.split(".")
    for i in range(len(parts)):
        candidate = ".".join(parts[i:])
        if candidate in normalized:
            return normalized[candidate]
    return None
