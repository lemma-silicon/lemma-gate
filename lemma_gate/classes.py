"""The names of the fault classes. What each one means is in faults.py."""

OPERATOR, TEMPORAL = "operator", "temporal"
LOCK_BYPASS = "cwe_1262_lock_bypass"
ACCESS_GUARD = "cwe_1280_access_guard"
RESET_LEAK = "cwe_1271_reset_leak"
CLASSES = (OPERATOR, TEMPORAL, LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK)
SECURITY = (LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK)
# A weakness can be named by its number alone, on the command line and in lemma.yaml.
SHORT = {"cwe_1262": LOCK_BYPASS, "cwe_1280": ACCESS_GUARD, "cwe_1271": RESET_LEAK}


def in_full(names: tuple[str, ...]) -> tuple[str, ...]:
    """The same classes with their full names. An unknown name stays as it is."""
    return tuple(SHORT.get(name, name) for name in names)


# The syntax node that an operator of the mutation engine edits, with the name that it has in the
# AST of Slang. Together with the rule and the line it says where a mutant comes from.
AST_KIND = {
    "relational": "BinaryOp", "arithmetic": "BinaryOp", "bitwise": "BinaryOp",
    "guard": "ConditionalStatement", "constant": "IntegerLiteral", "ignored": "NamedValue",
    "not_reset": "ExpressionStatement", "reset_value": "Assignment", "late": "Port",
    "pulse_lost": "Port", "pulse_cut": "Port",
}  # fmt: skip


def rule_id(fault_class: str, category: str) -> str:
    return f"mutate.{fault_class}.{category}"
