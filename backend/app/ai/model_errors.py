"""Small, focused exception hierarchy for the model abstraction layer.

Future provider implementations translate low-level failures (HTTP errors,
GPU/queue errors, malformed payloads, ...) into these predictable types.
No FastAPI dependency here — a future API layer translates these to HTTP
responses, not the other way around.
"""


class ModelError(Exception):
    """Base class for all model-layer errors."""


class ModelConfigurationError(ModelError):
    """The model layer itself is misconfigured: unknown alias, no default
    alias set, duplicate registration — not a provider-side failure."""


class ModelRequestError(ModelError):
    """The provider rejected the request itself (e.g. invalid parameters
    from the provider's point of view)."""


class ModelTimeoutError(ModelError):
    """The model call did not complete within the expected time."""


class ModelUnavailableError(ModelError):
    """The provider/model is currently unreachable or unavailable."""


class ModelStartingError(ModelUnavailableError):
    """The self-hosted model answers 503, as it does while it loads. A cold
    start takes minutes, so the caller should wait longer before trying again."""


class ModelRateLimitedError(ModelUnavailableError):
    """The provider refuses more requests for now."""


class ModelBusyError(ModelUnavailableError):
    """This server already runs as many model calls as it allows. Nothing was
    sent to the provider."""


class ModelResponseError(ModelError):
    """The provider returned something that couldn't be turned into a
    valid ModelResponse (e.g. a malformed payload)."""


class ModelEmptyResponseError(ModelResponseError):
    """The provider answered, but without any text. Unlike other failures this
    is an unusable answer, so tasks with a second attempt may ask again."""
