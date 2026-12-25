"""Запуск API с настройками выбранного окружения."""

import uvicorn

from .bootstrap import get_settings


def main() -> None:
    settings = get_settings()

    uvicorn.run(
        "app:create_app",
        factory=True,
        host=str(settings.api_host),
        port=settings.api_port,
        reload=settings.is_dev,
        reload_dirs=["app"] if settings.is_dev else None,
        workers=1,
        access_log=False,
    )


if __name__ == "__main__":
    main()
