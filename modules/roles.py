"""Account role names and the shared Sales/Techno-Sales field access boundary."""

FIELD_ROLES = frozenset({'SALES', 'TECHNO_SALES'})
ROLE_LABELS = {
    'SUPER_ADMIN': 'Super Admin',
    'MANAGEMENT': 'Management',
    'OFFICE': 'Office',
    'SALES': 'Sales',
    'TECHNO_SALES': 'Techno-Sales',
}
VALID_ROLES = frozenset(ROLE_LABELS)


def role_label(role):
    return ROLE_LABELS.get(role, str(role).replace('_', ' ').title())
