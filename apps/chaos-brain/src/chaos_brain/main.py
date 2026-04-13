import uvicorn

from chaos_brain.api.app import create_app
from chaos_brain.settings import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(create_app(), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
