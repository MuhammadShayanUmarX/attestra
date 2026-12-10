class AuditFailed(Exception):
    """Expected failure with a customer-facing code (e.g. repo access revoked)."""

    def __init__(self, code: str, message: str, refund: bool = True):
        super().__init__(message)
        self.code, self.message, self.refund = code, message, refund
