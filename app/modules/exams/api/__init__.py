"""HTTP-интерфейс банка и шаблонов."""

from .errors import install_error_handlers
from .exam_routes import router


__all__ = ["router", "install_error_handlers"]
