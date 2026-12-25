class AppError(Exception):

    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found(what: str) -> AppError:
    return AppError(404, "not_found", f"{what} was not found.")


def conflict(code: str, message: str, details=None) -> AppError:
    return AppError(409, code, message, details)
