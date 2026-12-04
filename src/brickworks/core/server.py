import uvicorn

from brickworks.core.main import create_app

if __name__ == "__main__":
    app = create_app()
    uvicorn.run(
        app,
        host="0.0.0.0",  # nosec
        port=8000,
    )
