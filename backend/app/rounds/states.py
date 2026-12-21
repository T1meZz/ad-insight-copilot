"""Round state machine. Any transition not listed here is refused."""
TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"DATA_READY", "FAILED", "CANCELLED"},
    "DATA_READY": {"ANALYZING", "CANCELLED"},
    "ANALYZING": {"DIAGNOSED", "FAILED", "DATA_READY"},                          # back to DATA_READY = recovery after a crash
    "DIAGNOSED": {"STRATEGY_PROPOSED", "COMPLETED", "CANCELLED", "ANALYZING", "FAILED"},  # COMPLETED = baseline round without action
    "STRATEGY_PROPOSED": {"PENDING_APPROVAL", "CANCELLED", "DIAGNOSED"},
    "PENDING_APPROVAL": {"APPROVED", "REJECTED", "CANCELLED", "DIAGNOSED"},
    "APPROVED": {"EXECUTING", "CANCELLED"},
    "EXECUTING": {"OBSERVING", "FAILED", "APPROVED"},
    "OBSERVING": {"EVALUATING", "ROLLED_BACK"},
    "EVALUATING": {"COMPLETED", "INCONCLUSIVE", "ROLLED_BACK", "OBSERVING"},
    "FAILED": {"DATA_READY", "APPROVED", "CANCELLED"},                           # retry from the step that failed
    "COMPLETED": set(), "REJECTED": set(), "CANCELLED": set(), "INCONCLUSIVE": set(), "ROLLED_BACK": set(),
}
TERMINAL = {k for k, v in TRANSITIONS.items() if not v}


class IllegalTransition(Exception):
    def __init__(self, a: str, b: str):
        super().__init__(f"A round in state {a} cannot move to {b}.")


def check(a: str, b: str) -> None:
    if b not in TRANSITIONS[a]:
        raise IllegalTransition(a, b)
