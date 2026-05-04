from app.core.config import Settings


def test_debug_parser_accepts_common_dev_values():
    settings = Settings(debug="development")
    assert settings.debug is True


def test_debug_parser_accepts_common_prod_values():
    settings = Settings(debug="production")
    assert settings.debug is False


def test_cors_origins_include_frontend_and_deduplicate():
    settings = Settings(
        frontend_url="http://localhost:3000/",
        cors_allowed_origins="http://localhost:3000,http://127.0.0.1:3000",
    )

    origins = settings.cors_origins
    assert "http://localhost:3000" in origins
    assert "http://127.0.0.1:3000" in origins
    assert origins.count("http://localhost:3000") == 1
