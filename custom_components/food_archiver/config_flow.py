"""설정: 프리고 앱으로 QR 연결(토큰 칸을 비우면) 또는 HA 기기 토큰 직접 넣기. 저장하기 전에 /board로 확인한다.

같은 길을 세 곳에서 쓴다: 통합 추가(user), 재구성(reconfigure: 주소를 바꾸거나 QR로 새로 잇기), 재인증(reauth: 앱 가족 화면에서
이 HA를 끊어 서버가 401을 주면 HA가 "다시 연결"을 띄움, 주소는 그대로 토큰만). 재구성·재인증은 기존 항목을 고치므로 센서·대시보드가 그대로 남는다.

QR 연결은 서버 src/pair.ts의 길(브라우저 익스텐션 연결과 같음): 이쪽이 기기 토큰을 만들어 해시만 POST /pair {kind: ha}로 보내고
QR(<서버>/pair/<코드>)과 코드를 띄운다. 가족이 앱의 설정 → [기기 연결]에서 찍어 승인하면 그 토큰이
그 가구의 ha 기기가 된다. 평문 토큰은 서버를 지나지 않는다. 승인은 [확인]을 누를 때 POST /pair/status로 본다.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    QrCodeSelector,
    QrCodeSelectorConfig,
    QrErrorCorrectionLevel,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_TOKEN, CONF_URL, DEFAULT_URL, DOMAIN
from .coordinator import InvalidAuth, request


class FoodArchiverConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._url = DEFAULT_URL
        self._pair: dict[str, str] | None = None  # 서버가 준 세션(id·url·display_code)과 이쪽이 만든 token

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self._form({})
        self._url = user_input[CONF_URL].rstrip("/")
        await self.async_set_unique_id(self._url)
        self._abort_if_unique_id_configured()
        return await self._token_or_pair(user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        if user_input is None:
            self._url = entry.data[CONF_URL]
            return self._form({})
        self._url = user_input[CONF_URL].rstrip("/")
        if self._url != entry.unique_id:  # 주소를 바꾸면 그 주소가 다른 항목에 없어야
            await self.async_set_unique_id(self._url)
            self._abort_if_unique_id_configured()
        return await self._token_or_pair(user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._url = entry_data[CONF_URL]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self._form({})
        return await self._token_or_pair(user_input)

    async def _token_or_pair(self, user_input: dict[str, Any]) -> ConfigFlowResult:
        token = (user_input.get(CONF_TOKEN) or "").strip()
        if not token:
            return await self.async_step_pair()
        if errors := await self._check(token):
            return self._form(errors)
        return self._done(token)

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._pair:
            status = await self._status(self._pair["id"])
            if status == "approved":
                if not (errors := await self._check(self._pair["token"])):
                    return self._done(self._pair["token"])
            elif status == "expired":
                self._pair = None  # 5분이 지났으면 새 QR
                errors["base"] = "pair_expired"
            else:
                errors["base"] = "pair_pending" if status == "pending" else "cannot_connect"
        if self._pair is None:
            try:
                self._pair = await self._start()
            except (aiohttp.ClientError, TimeoutError, KeyError, ValueError):
                return self._form({"base": "cannot_connect"})
        qr = QrCodeSelector(QrCodeSelectorConfig(data=self._pair["url"], scale=6, error_correction_level=QrErrorCorrectionLevel.MEDIUM))
        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({vol.Optional("qr"): qr}),
            errors=errors,
            description_placeholders={"code": self._pair["display_code"]},
        )

    def _form(self, errors: dict[str, str]) -> ConfigFlowResult:
        """첫 화면: 추가·재구성은 주소와 토큰, 재인증은 토큰만(주소는 그대로)."""
        token = {vol.Optional(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
        if self.source == SOURCE_REAUTH:
            return self.async_show_form(step_id="reauth_confirm", data_schema=vol.Schema(token), errors=errors, description_placeholders={"url": self._url})
        schema = vol.Schema({vol.Required(CONF_URL, default=self._url): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)), **token})
        return self.async_show_form(step_id="reconfigure" if self.source == SOURCE_RECONFIGURE else "user", data_schema=schema, errors=errors)

    def _done(self, token: str) -> ConfigFlowResult:
        """확인한 토큰으로 끝낸다: 추가면 새 항목, 재인증·재구성이면 그 항목을 고치고 다시 불러옴."""
        data = {CONF_URL: self._url, CONF_TOKEN: token}
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data_updates={CONF_TOKEN: token})
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(self._get_reconfigure_entry(), unique_id=self._url, data=data)
        return self.async_create_entry(title="Food Archiver", data=data)

    async def _check(self, token: str) -> dict[str, str]:
        """이 토큰으로 보드가 읽히면 빈 dict, 아니면 오류."""
        try:
            status, _, _ = await request(async_get_clientsession(self.hass), self._url, token, "GET", "/board")
        except InvalidAuth:
            return {"base": "invalid_auth"}
        except (aiohttp.ClientError, TimeoutError):
            return {"base": "cannot_connect"}
        return {} if status == 200 else {"base": "cannot_connect"}

    async def _post(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        async with asyncio.timeout(20):
            async with async_get_clientsession(self.hass).post(f"{self._url}{path}", json=body) as resp:
                return resp.status, await resp.json(content_type=None)

    async def _start(self) -> dict[str, str]:
        token = f"fa_{secrets.token_urlsafe(32)}"  # 서버가 만드는 기기 토큰과 같은 모양
        status, body = await self._post("/pair", {"token_hash": hashlib.sha256(token.encode()).hexdigest(), "kind": "ha"})
        if status != 201:
            raise aiohttp.ClientError(f"pair {status}")
        return {"id": body["id"], "url": body["url"], "display_code": body["display_code"], "token": token}

    async def _status(self, pair_id: str) -> str | None:
        """approved·pending·expired, 서버에 닿지 않으면 None."""
        try:
            status, body = await self._post("/pair/status", {"id": pair_id})
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None
        return body.get("status") if status == 200 and isinstance(body, dict) else None
