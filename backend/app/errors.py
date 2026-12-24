class Problem(Exception):
    """An error whose message is safe and useful to show to the person."""

    def __init__(self, message: str, status: int = 400, field: str | None = None):
        super().__init__(message)
        self.message, self.status, self.field = message, status, field
