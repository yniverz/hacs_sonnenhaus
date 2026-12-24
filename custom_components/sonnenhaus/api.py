"""The one call Sonnenhaus offers to other programs."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=10)


class SonnenhausError(Exception):
    """It didn't work this time."""


class SonnenhausAuthError(SonnenhausError):
    """The access key isn't valid (any more)."""


class SonnenhausApi:
    """Delivers values, switches automations, and gets the state back."""

    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        """Nothing is sent yet."""
        self._session = session
        self._url = f"{url.rstrip('/')}/api/remote"
        self._key = key

    async def sync(
        self,
        values: dict[str, float | None] | None = None,
        switches: dict[int, bool] | None = None,
    ) -> dict[str, Any]:
        """Send what is new and return the state."""
        body: dict[str, Any] = {"values": values or {}}
        if switches:
            body["switches"] = {str(k): v for k, v in switches.items()}
        try:
            async with self._session.post(
                self._url,
                json=body,
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=TIMEOUT,
                allow_redirects=False,  # the key is only for this address
            ) as answer:
                if answer.status == 401:
                    raise SonnenhausAuthError("the access key was refused")
                if answer.status != 200:
                    raise SonnenhausError(f"answered with status {answer.status}")
                data = await answer.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise SonnenhausError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict) or data.get("api") != 1:
            raise SonnenhausError("this isn't a Sonnenhaus that fits this integration")
        return data
