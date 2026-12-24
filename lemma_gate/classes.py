"""The names of the fault classes. What each one means is in faults.py."""

OPERATOR, TEMPORAL = "operator", "temporal"
LOCK_BYPASS = "cwe_1262_lock_bypass"
ACCESS_GUARD = "cwe_1280_access_guard"
RESET_LEAK = "cwe_1271_reset_leak"
CLASSES = (OPERATOR, TEMPORAL, LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK)
