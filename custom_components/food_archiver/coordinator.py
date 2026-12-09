"""서버 보드(GET /board) 하나를 30초마다 읽어 센서·To-do·지도 이미지·카드(websocket)가 같이 쓴다.

ETag로 읽어 바뀐 게 없으면 304라 그대로 둔다. 저장한 레시피 요약(GET /recipes)은 보드에 "recipes"로 얹는다. 동작(서비스·To-do·사진)은 여기서 서버로 보내고, 성공하면 보드를
바로 다시 읽고 food_archiver_changed 이벤트를 낸다. 가구 범위는 기기 토큰이 정한다.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_TOKEN, CONF_URL, DOMAIN, EVENT_CHANGED, REASONS, RECIPES_INTERVAL, SCAN_INTERVAL, tr

_LOGGER = logging.getLogger(__name__)


class InvalidAuth(Exception):
    """기기 토큰이 틀림(401)."""


async def request(
    session: aiohttp.ClientSession, url: str, token: str, method: str, path: str, *, json: Any = None, data: bytes | None = None, headers: dict[str, str] | None = None
) -> tuple[int, Any, aiohttp.typedefs.LooseHeaders]:
    """서버 요청 하나. (상태, JSON 또는 바이트, 응답 헤더). 401이면 InvalidAuth."""
    async with asyncio.timeout(20):
        async with session.request(
            method, f"{url.rstrip('/')}{path}", json=json, data=data, headers={"Authorization": f"Bearer {token}", **(headers or {})}
        ) as resp:
            if resp.status == 401:
                raise InvalidAuth
            if resp.content_type == "application/json":
                return resp.status, await resp.json(), resp.headers
            return resp.status, await resp.read(), resp.headers


def _brief(recipe: dict[str, Any]) -> dict[str, Any]:
    """레시피 한 줄: missing = 재고에 없는 재료 이름, expiring = 곧 끝나는 재고 중 이 레시피가 쓰는 것."""
    return {"id": recipe["id"], "title": recipe["title"], "missing": recipe["missing"], "expiring": recipe["expiring"]}


class FoodArchiverCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        # always_update=False: 304로 같은 보드를 돌려주면 엔티티·구독자를 깨우지 않는다.
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=SCAN_INTERVAL, always_update=False)
        self._session = async_get_clientsession(hass)
        self._etag: str | None = None
        self._recipes_due = 0.0  # loop 시각. 이때가 지나면 레시피 요약을 다시 읽는다

    async def request(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        status, body, _ = await request(self._session, self.config_entry.data[CONF_URL], self.config_entry.data[CONF_TOKEN], method, path, **kwargs)
        return status, body

    async def _async_update_data(self) -> dict[str, Any]:
        headers = {"If-None-Match": self._etag} if self._etag and self.data else {}
        try:
            status, body, resp_headers = await request(
                self._session, self.config_entry.data[CONF_URL], self.config_entry.data[CONF_TOKEN], "GET", "/board", headers=headers
            )
        except InvalidAuth as err:
            # 앱 가족 화면에서 이 HA를 끊었거나 토큰이 바뀜: HA가 재인증("다시 연결")을 띄운다(config_flow의 reauth)
            raise ConfigEntryAuthFailed("서버가 기기 토큰을 받지 않음(401)") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"서버에 닿지 않음: {err}") from err
        if status == 304:
            body = self.data
        elif status != 200 or not isinstance(body, dict):
            raise UpdateFailed(f"보드를 읽지 못함({status})")
        else:
            self._etag = resp_headers.get("ETag")
        # 레시피 요약은 보드에 "recipes"로 얹는다(센서·카드가 같이 봄). 재고가 바뀌면 만들 수 있는 것도 바뀌니
        # 보드가 바뀔 때, 그리고 RECIPES_INTERVAL마다. 못 읽으면 전 것 그대로(보드까지 실패로 만들지 않음).
        recipes = (self.data or {}).get("recipes")
        if status == 200 or self.hass.loop.time() >= self._recipes_due:
            recipes = await self._recipes(recipes)
        if body is self.data and recipes == body.get("recipes"):
            return self.data  # 같은 객체 → always_update=False라 아무도 안 깨움
        return {**body, "recipes": recipes}

    async def _recipes(self, previous: dict[str, Any] | None) -> dict[str, Any] | None:
        """저장한 레시피 요약: saved(개수), ready(지금 재료가 다 있는 것), picks(오늘 뭐 해 먹지 — 앱 홈과 같은 고르기)."""
        try:
            status, body = await self.request("GET", "/recipes")
            if status != 200 or not isinstance(body, dict):
                raise ValueError(f"recipes {status}")
            items = {r["id"]: r for r in body["items"]}
            summary = {
                "saved": len(items),
                "ready": [_brief(r) for r in items.values() if r["total"] and not r["missing"]],
                "picks": [_brief(items[i]) for i in body.get("picks", []) if i in items],
            }
        except (InvalidAuth, aiohttp.ClientError, TimeoutError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("레시피 요약을 읽지 못함: %r", err)
            return previous
        self._recipes_due = self.hass.loop.time() + RECIPES_INTERVAL.total_seconds()
        return summary

    async def act(self, method: str, path: str, *, json: Any = None, data: bytes | None = None, headers: dict[str, str] | None = None) -> Any:
        """바꾸는 요청. 404는 사용자가 고칠 수 있는 오류, 바뀌었으면 보드를 바로 다시 읽고 이벤트."""
        try:
            status, body = await self.request(method, path, json=json, data=data, headers=headers)
        except InvalidAuth as err:
            raise HomeAssistantError(tr(self.hass, "서버가 기기 토큰을 받지 않아요(401).", "The server did not accept the device token (401).")) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(tr(self.hass, f"서버에 닿지 않아요: {err}", f"Can't reach the server: {err}")) from err
        if status == 404:
            missing = body.get("error") if isinstance(body, dict) else status
            raise ServiceValidationError(tr(self.hass, f"서버에 없어요: {missing}", f"Not found on the server: {missing}"))
        if status == 409 and isinstance(body, dict) and body.get("error") in REASONS:
            raise ServiceValidationError(tr(self.hass, *REASONS[body["error"]]))
        if status >= 400:
            raise HomeAssistantError(tr(self.hass, f"서버가 거절했어요({status}): {body}", f"The server refused ({status}): {body}"))
        if not (isinstance(body, dict) and body.get("changed") is False):
            # 이벤트 먼저: 패널 sync(패키지 자동화)가 보드 다시 읽기(약 1초)와 같이 돈다
            self.hass.bus.async_fire(EVENT_CHANGED, {"method": method, "path": path})
            await self.async_refresh()
        return body
