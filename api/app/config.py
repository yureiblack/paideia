"""Application settings, loaded from the environment and type-checked.

Purpose
-------
Centralized application configuration.

Loads environment variables into one typed and validated Settings object.
This avoids reading raw strings and repeating parsing, defaults, and validation
throughout the codebase.

Configuration is validated once at startup, so errors are caught early.
This module only handles configuration and does not depend on application logic.

It is the bottom of the dependency chain:
everything may import it, it imports nothing of ours.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# This file is api/app/config.py, so three levels up is the repository root,
# which is where .env lives. Derived from __file__ rather than the working
# directory, so it resolves correctly no matter where the server is started.
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Every value the backend reads from the environment.

    Each attribute below is one setting, and its type annotation is the
    validation rule. Pydantic reads the matching environment variable, converts
    it to that type, and refuses to start if it cannot.
    """

    # env_file says where to read values from. extra="ignore" tolerates
    # variables in .env that belong to other tools, rather than rejecting them.
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # Matched to the DATABASE_URL variable, case-insensitively. Deliberately has
    # no default: a missing .env should stop the app at startup, not silently
    # connect somewhere unexpected.
    database_url: str

    # Redis, which wakes the background job worker when a job is queued
    # (decision record 18). The jobs themselves live in Postgres. Defaults to
    # the container from docker-compose.yml.
    redis_url: str = "redis://localhost:6379/0"

    # How the API and the worker log (app/logs.py, decision record 21): one
    # JSON object per line, or readable text for working locally; and the
    # least severe level written.
    log_format: Literal["json", "text"] = "json"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Browser origins allowed to call this API, as a comma-separated list.
    # Defaults to the local Next.js dev server, which is safe to assume: it
    # only ever permits a page running on this same machine.
    cors_origins: str = "http://localhost:3000"

    @field_validator("cors_origins")
    @classmethod
    def no_wildcard_origin(cls, value: str) -> str:
        """Refuse "*": the page signs in with a cookie (decision record 32),
        and a wildcard would let any site make requests that carry it."""
        if any(origin.strip() == "*" for origin in value.split(",")):
            raise ValueError(
                "CORS_ORIGINS may not be *: name the page's address, such as "
                "https://paideia.example.com"
            )
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        """cors_origins as a clean list, ignoring blanks and stray spaces."""
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]

    # Signing in (decision record 32). A session lasts session_days from the
    # moment of signing in. session_cookie_secure sends the session's cookie
    # only over HTTPS. Unset, it follows the request: secure when the request
    # came over HTTPS. Behind a proxy that ends HTTPS and forwards plain HTTP,
    # the API cannot tell, so a deployment sets it to true.
    session_days: int = Field(default=30, gt=0)
    session_cookie_secure: bool | None = None

    # Where uploaded PDFs are stored, under uploads/<environment id>/. Outside
    # the database on purpose: Postgres holds the extracted text, the disk holds
    # the original files. A relative path is taken from the repository root, so
    # the location never depends on which folder the server was started from.
    data_dir: Path = REPO_ROOT / "data"

    # The largest PDF accepted, in megabytes. Must be at least 1.
    max_upload_mb: int = Field(default=50, gt=0)

    # The most pages a PDF may have. A longer one fails as soon as it is
    # opened, before any text is extracted or embedded, so a small file with
    # a huge page count cannot occupy the worker for hours (record 21).
    max_pages: int = Field(default=1000, gt=0)

    # Reading the text of a page that is a picture, a scan or a photograph,
    # with Tesseract (decision record 29). Used when Tesseract is installed
    # and ocr is on; ocr_language names Tesseract's languages, joined by +
    # ("eng+deu"), and ocr_dpi the resolution the page is read at.
    ocr: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = Field(default=300, gt=0)

    # While the worker runs a job, the Mac is kept from sleeping because it
    # is idle (app/awake.py): a sleeping Mac runs nothing. false lets it
    # sleep; where macOS's caffeinate is not found, nothing is done anyway.
    keep_awake: bool = True

    # The local embedding model and the size of the vectors it produces. The
    # database column is vector(384), so a model of another size needs a
    # migration as well as these two settings.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = Field(default=384, gt=0)

    # The local cross-encoder that reorders search candidates, reading the
    # query and each passage together. Decision record 06 explains the choice.
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # The sizes of each stage of a search. Keyword search and semantic search
    # each contribute their best top_k_lexical and top_k_dense chunks; the two
    # lists are merged, and the best candidate_pool of the merged list are
    # reordered by the reranker. final_k is how many results a search returns
    # when the request does not say, at most 50.
    retrieval_top_k_lexical: int = Field(default=30, gt=0)
    retrieval_top_k_dense: int = Field(default=30, gt=0)
    retrieval_candidate_pool: int = Field(default=30, gt=0)
    retrieval_final_k: int = Field(default=10, gt=0, le=50)

    # The local language model, served by Ollama on this machine (decision
    # record 08). llm_context_tokens is how much text the model reads at once,
    # question and answer together. llm_timeout_seconds limits one request;
    # failed requests are retried up to llm_max_retries times.
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "ministral-3:8b"
    # The model that reads a page's text and maths from its image, served by
    # the same Ollama (decision record 36): a small model made for reading
    # documents, pulled from Hugging Face. Figures are read by llm_model.
    page_model: str = "hf.co/mradermacher/OvisOCR3-GGUF:Q8_0"
    llm_context_tokens: int = Field(default=16384, gt=0)
    llm_timeout_seconds: float = Field(default=300, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)

    # Where downloaded models are cached, so each is fetched from the internet
    # only once. Separate from data_dir so the tests, which give every test its
    # own empty data folder, still share one downloaded copy.
    model_dir: Path = REPO_ROOT / "data" / "models"

    @field_validator("data_dir", "model_dir")
    @classmethod
    def resolve_from_repo_root(cls, path: Path) -> Path:
        """Anchor a relative path at the repository root."""
        return path if path.is_absolute() else REPO_ROOT / path

    @property
    def max_upload_bytes(self) -> int:
        """max_upload_mb in bytes, the unit uploads are counted in."""
        return self.max_upload_mb * 1024 * 1024


# The single shared instance, built once when this module is first imported.
# Every other module imports this object rather than constructing its own, so
# configuration is read and validated exactly once per process.
settings = Settings()
