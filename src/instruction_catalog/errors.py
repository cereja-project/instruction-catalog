"""Stable, content-free diagnostics for callers and the authoring CLI."""


class CatalogError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message}
