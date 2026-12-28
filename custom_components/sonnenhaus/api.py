"""What Sonnenhaus offers to other programs."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=10)


class SonnenhausError(Exception):
    """It didn't work this time."""


class SonnenhausAuthError(SonnenhausError):
    """The access key isn't valid (any more)."""


class SonnenhausNoHouse(SonnenhausError):
    """There is no 3D house, or Sonnenhaus is older than 0.10."""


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

    async def picture(self, tag: str | None = None) -> tuple[str, bytes] | None:
        """Return the 3D house with the code that draws it, and its tag. None: it is still the one with this tag."""
        headers = {"Authorization": f"Bearer {self._key}"}
        if tag:
            headers["If-None-Match"] = tag
        try:
            async with self._session.get(
                f"{self._url}/house", headers=headers, timeout=TIMEOUT, allow_redirects=False
            ) as answer:
                if answer.status == 304:
                    return None
                if answer.status in (401, 404):  # an old Sonnenhaus answers like to a stranger
                    raise SonnenhausNoHouse("there is no 3D house")
                if answer.status != 200:
                    raise SonnenhausError(f"answered with status {answer.status}")
                return answer.headers.get("ETag", ""), await answer.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SonnenhausError(str(err) or type(err).__name__) from err

    async def still(self, name: str, tag: str | None = None) -> tuple[str, bytes] | None:
        """Return a ready-made picture of the house and its tag. None: it is still the one with this tag."""
        headers = {"Authorization": f"Bearer {self._key}"}
        if tag:
            headers["If-None-Match"] = tag
        try:
            async with self._session.get(
                f"{self._url}/stills/{name}", headers=headers, timeout=TIMEOUT, allow_redirects=False
            ) as answer:
                if answer.status == 304:
                    return None
                if answer.status in (401, 404):  # none yet, or a Sonnenhaus older than 0.17
                    raise SonnenhausNoHouse("there is no such picture")
                if answer.status != 200:
                    raise SonnenhausError(f"answered with status {answer.status}")
                return answer.headers.get("ETag", ""), await answer.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SonnenhausError(str(err) or type(err).__name__) from err
