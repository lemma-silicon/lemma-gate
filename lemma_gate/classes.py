"""The names of the fault classes. What each one means is in faults.py and ast_mutate.py."""

OPERATOR, TEMPORAL = "operator", "temporal"
LOCK_BYPASS = "cwe_1262_lock_bypass"
ACCESS_GUARD = "cwe_1280_access_guard"
RESET_LEAK = "cwe_1271_reset_leak"
SECURITY = (LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK)
# The families of bugs that designers make, found in the syntax tree of slang.
PART_SELECT, SHIFT_OP, TERNARY_MUX = "part_select", "shift_op", "ternary_mux"
CASE_DROP, FSM_REDIRECT = "case_drop", "fsm_redirect"
CONST_BOUNDARY, CONCAT_REORDER = "const_boundary", "concat_reorder"
RTL_BUGS = (
    PART_SELECT, SHIFT_OP, TERNARY_MUX, CASE_DROP, FSM_REDIRECT, CONST_BOUNDARY, CONCAT_REORDER,
)  # fmt: skip
CLASSES_1_0 = (OPERATOR, TEMPORAL, *SECURITY)  # those that the method "bounded" knows
CLASSES = (*CLASSES_1_0, *RTL_BUGS)
# A weakness can be named by its number alone, on the command line and in lemma.yaml.
SHORT = {"cwe_1262": LOCK_BYPASS, "cwe_1280": ACCESS_GUARD, "cwe_1271": RESET_LEAK}
# One name for several classes.
GROUPS = {"rtl_bugs": RTL_BUGS, "security": SECURITY}


def in_full(names: tuple[str, ...]) -> tuple[str, ...]:
    """The same classes with their full names. An unknown name stays as it is."""
    return tuple(
        full for name in names for full in GROUPS.get(name, (SHORT.get(name, name),))
    )  # fmt: skip


# What a fault of each class is, in one line, for every report.
TITLES = {
    OPERATOR: ("Operator", "One wrong operator, guard or constant"),
    TEMPORAL: ("Temporal", "An output one cycle late, or a pulse cut short"),
    LOCK_BYPASS: ("CWE-1262", "A register lock or write enable that does not hold"),
    ACCESS_GUARD: ("CWE-1280", "An error, privilege or address check, weakened or late"),
    RESET_LEAK: ("CWE-1271", "A register with a wrong value after reset"),
    PART_SELECT: ("Part select", "A slice or an index that is one off"),
    SHIFT_OP: ("Shift", "A shift in the wrong direction"),
    TERNARY_MUX: ("Multiplexer", "The two arms of a choice swapped"),
    CASE_DROP: ("Case item", "An item or the default of a case statement missing"),
    FSM_REDIRECT: ("Next state", "A state machine that goes to another legal state"),
    CONST_BOUNDARY: ("Constant", "A constant at the end of its range"),
    CONCAT_REORDER: ("Concatenation", "Two parts of a concatenation swapped"),
}

# The syntax node that an operator of the mutation engine edits, with the name that it has in the
# AST of Slang. Together with the rule and the line it says where a mutant comes from.
AST_KIND = {
    "relational": "BinaryOp", "arithmetic": "BinaryOp", "bitwise": "BinaryOp",
    "guard": "ConditionalStatement", "constant": "IntegerLiteral", "ignored": "NamedValue",
    "not_reset": "ExpressionStatement", "reset_value": "Assignment", "late": "Port",
    "pulse_lost": "Port", "pulse_cut": "Port",
    "range_shifted": "RangeSelect", "range_shorter": "RangeSelect", "index_off": "ElementSelect",
    "shift_direction": "BinaryOp", "arms_swapped": "ConditionalOp", "case_item": "Case",
    "case_default": "Case", "next_state": "NamedValue", "boundary_value": "IntegerLiteral",
    "operands_swapped": "Concatenation",
}  # fmt: skip


def rule_id(fault_class: str, category: str) -> str:
    return f"mutate.{fault_class}.{category}"
