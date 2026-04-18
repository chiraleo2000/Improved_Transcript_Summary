"""Tenacity-backed retry wrappers for external service calls.

Used for transient-error tolerance on Azure Speech / Azure OpenAI requests.
"""
from __future__ import annotations

import logging

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

logger = logging.getLogger(__name__)


# Retry on broad network-ish exceptions. Callers can compose more specific
# predicates via ``retry_if_exception_type`` directly when needed.
def external_retry(
    attempts: int = 5,
    min_wait: float = 0.5,
    max_wait: float = 8.0,
):
    """Return a tenacity decorator with exponential backoff + jitter.

    Example::

        @external_retry()
        def call_openai(...): ...
    """
    return retry(
        stop=stop_after_attempt(attempts),
        wait=wait_exponential_jitter(initial=min_wait, max=max_wait, jitter=0.5),
        retry=retry_if_exception_type((OSError, TimeoutError, ConnectionError)),
        reraise=True,
    )
