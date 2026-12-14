"""Food Archiver: 재고·장보기 서버와 HA를 잇는 통합.

센서(곧 끝나는 재고, 떨어져 가는 재고, 확인 대기, 장보기, 재고, 만들 수 있는 레시피), 채널별 장보기 To-do, 냉장고 지도 이미지, 품목 서비스,
보관 장소·칸 서비스,
냉장고 지도 카드(www/food-archiver-card.js, 손으로 리소스를 더하지 않게 자동 등록)와 카드용 websocket
(food_archiver/board, food_archiver/subscribe, food_archiver/places), 상품 사진 HTTP view(올리기·받기).
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import aiohttp
import voluptuous as vol
from aiohttp import web

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.http import KEY_HASS
from homeassistant.helpers.typing import ConfigType

from .const import CHANNELS, DOMAIN, tr
from .coordinator import FoodArchiverCoordinator, InvalidAuth

PLATFORMS = [Platform.SENSOR, Platform.TODO, Platform.IMAGE]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
MAX_IMAGE_BYTES = 1024 * 1024
CARD_URL = "/food_archiver/food-archiver-card.js"
CARD_PATH = Path(__file__).parent / "www" / "food-archiver-card.js"

type FoodArchiverConfigEntry = ConfigEntry[FoodArchiverCoordinator]


def _coordinator(hass: HomeAssistant) -> FoodArchiverCoordinator:
    # ponytail: 집에 서버 하나라 처음 불러온 항목을 쓴다. 여러 개가 되면 서비스에 entry_id를 받는다.
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(_not_loaded(hass))
    return entries[0].runtime_data


def _not_loaded(hass: HomeAssistant) -> str:
    return tr(hass, "Food Archiver가 아직 불러와지지 않았어요.", "Food Archiver isn't loaded yet.")


ITEM = {vol.Required("item_id"): cv.string}
# 주소에 들어가는 id라 글자를 좁힌다(서버 id는 uuid에서 -를 뺀 것)
ID = vol.All(cv.string, vol.Match(r"^[0-9A-Za-z-]{1,64}$"))
PLACE = {vol.Required("place_id"): ID}
ZONE = {vol.Required("zone_id"): ID}
NAME = vol.All(cv.string, vol.Strip, vol.Length(min=1, max=30))  # 서버 places.ts NAME과 같게
PRODUCT_NAME = vol.All(cv.string, vol.Strip, vol.Length(min=1, max=100))  # 서버 products.ts Patch의 name과 같게
SERVICES: dict[str, tuple[vol.Schema, Any]] = {
    "used_up": (
        vol.Schema({**ITEM, vol.Optional("shop", default=False): cv.boolean}),
        lambda c: ("POST", f"/stock/{c.data['item_id']}/used-up", {"shop": c.data["shop"]}),
    ),
    "low": (vol.Schema(ITEM), lambda c: ("POST", f"/stock/{c.data['item_id']}/low", None)),
    "discard": (vol.Schema(ITEM), lambda c: ("POST", f"/stock/{c.data['item_id']}/discard", None)),
    "move": (
        vol.Schema({**ITEM, vol.Optional("zone_id", default=""): cv.string}),  # 비우면 자리 미정
        lambda c: ("POST", f"/stock/{c.data['item_id']}/move", {"zone_id": c.data["zone_id"]}),
    ),
    # 날짜·수량 고치기(앱 품목 화면의 [날짜]). 날짜를 넣으면 서버가 "직접 넣음"으로 남기고, null이면 모름.
    "edit": (
        vol.All(
            vol.Schema(
                {
                    **ITEM,
                    vol.Optional("expires_at"): vol.Any(None, cv.date),
                    vol.Optional("quantity"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0, max=9999))),
                }
            ),
            cv.has_at_least_one_key("expires_at", "quantity"),
        ),
        lambda c: ("PATCH", f"/stock/{c.data['item_id']}", {k: v.isoformat() if isinstance(v, date) else v for k, v in c.data.items() if k != "item_id"}),
    ),
    # text(적은 그대로)나 product_id(재고·전에 산 상품, 카드의 [장보기에 추가]) 중 하나는 있어야 한다.
    "add_shopping": (
        vol.All(
            vol.Schema({vol.Optional("text"): cv.string, vol.Optional("product_id"): cv.string, vol.Optional("channel", default="any"): vol.In(list(CHANNELS))}),
            cv.has_at_least_one_key("text", "product_id"),
        ),
        lambda c: ("POST", "/shopping", dict(c.data)),
    ),
    # 상품 이름 바꾸기(앱 품목 시트의 이름 연필과 같은 PATCH /products/:id, 카드 시트의 연필). 이름은 상품 단위라 같은 상품의 다른 재고도 같이 바뀐다.
    "rename_product": (
        vol.Schema({vol.Required("product_id"): ID, vol.Required("name"): PRODUCT_NAME}),
        lambda c: ("PATCH", f"/products/{c.data['product_id']}", {"name": c.data["name"]}),
    ),
    # 보관 장소와 칸(앱 설정 > 보관 장소, 서버 src/places.ts). 형태는 서버가 아는 것(food_archiver/places의 templates).
    # 재고가 있는 칸·첫 장소 지우기 같은 것은 서버가 409로 막고, 그 까닭은 const.REASONS로 보여 준다.
    "add_place": (vol.Schema({vol.Required("template"): cv.string, vol.Optional("name"): NAME}), lambda c: ("POST", "/places", dict(c.data))),
    "rename_place": (vol.Schema({**PLACE, vol.Required("name"): NAME}), lambda c: ("PATCH", f"/places/{c.data['place_id']}", {"name": c.data["name"]})),
    "remove_place": (vol.Schema(PLACE), lambda c: ("DELETE", f"/places/{c.data['place_id']}", None)),
    "add_zone": (
        # 있는 기둥이면 그 끝에(종류는 기둥을 따름), 새 기둥이면 kind가 있어야 한다
        vol.Schema({**PLACE, vol.Required("name"): NAME, vol.Required("column"): NAME, vol.Optional("kind"): vol.In(["fridge", "freezer", "room"])}),
        lambda c: ("POST", f"/places/{c.data['place_id']}/zones", {"name": c.data["name"], "col": c.data["column"], **({"kind": c.data["kind"]} if "kind" in c.data else {})}),
    ),
    "rename_zone": (vol.Schema({**ZONE, vol.Required("name"): NAME}), lambda c: ("PATCH", f"/zones/{c.data['zone_id']}", {"name": c.data["name"]})),
    "remove_zone": (vol.Schema(ZONE), lambda c: ("DELETE", f"/zones/{c.data['zone_id']}", None)),
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def handle(call: ServiceCall) -> None:
        method, path, body = SERVICES[call.service][1](call)
        await _coordinator(hass).act(method, path, json=body)

    for name, (schema, _) in SERVICES.items():
        hass.services.async_register(DOMAIN, name, handle, schema=schema)
    websocket_api.async_register_command(hass, ws_board)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_places)
    hass.http.register_view(ProductImageView())
    # 카드: CardView가 내주고 모든 대시보드에 모듈로 넣는다(대시보드 리소스를 손으로 더하지 않게). ?v=는 재시작 때 파일 시각.
    hass.http.register_view(CardView())
    mtime = await hass.async_add_executor_job(os.path.getmtime, CARD_PATH)
    add_extra_js_url(hass, f"{CARD_URL}?v={int(mtime)}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FoodArchiverConfigEntry) -> bool:
    coordinator = FoodArchiverCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FoodArchiverConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


# 카드(H3)용: 지금 보드 한 번, 또는 보드가 바뀔 때마다. 센서 속성에는 보드를 통째로 넣지 않는다(크기).
@websocket_api.websocket_command({vol.Required("type"): "food_archiver/board"})
@callback
def ws_board(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", _not_loaded(hass))
        return
    connection.send_result(msg["id"], entries[0].runtime_data.data)


@websocket_api.websocket_command({vol.Required("type"): "food_archiver/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", _not_loaded(hass))
        return
    coordinator: FoodArchiverCoordinator = entries[0].runtime_data

    @callback
    def push() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], coordinator.data))

    connection.subscriptions[msg["id"]] = coordinator.async_add_listener(push)
    connection.send_result(msg["id"])
    push()


# 카드의 보관 장소 고치기 화면용: 장소·기둥·칸(칸마다 재고 수)과 고를 수 있는 형태. 서버 GET /places 그대로.
@websocket_api.websocket_command({vol.Required("type"): "food_archiver/places"})
@websocket_api.async_response
async def ws_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", _not_loaded(hass))
        return
    try:
        status, body = await entries[0].runtime_data.request("GET", "/places")
    except (InvalidAuth, aiohttp.ClientError, TimeoutError) as err:
        connection.send_error(msg["id"], "unreachable", tr(hass, f"서버에 닿지 않아요: {err!r}", f"Can't reach the server: {err!r}"))
        return
    if status != 200 or not isinstance(body, dict):
        connection.send_error(msg["id"], "server_error", tr(hass, f"보관 장소를 읽지 못했어요({status}).", f"Couldn't read storage places ({status})."))
        return
    connection.send_result(msg["id"], body)


class CardView(HomeAssistantView):
    """카드 JS. 로그인 없이 내준다(모듈 import에는 HA 로그인이 실리지 않음. 비밀은 없음).

    no-cache: 받아 둔 것을 쓰기 전에 늘 다시 묻게 한다(같으면 304). 캐시 헤더가 없으면 브라우저가 어림으로 몇 시간씩
    옛 파일을 써서, JS만 고쳐 올린 뒤에도 기기마다 옛 카드가 남는다(2026-11-17에 겪음).
    """

    url = CARD_URL
    name = "food_archiver:card"
    requires_auth = False

    async def get(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(CARD_PATH, headers={"Cache-Control": "no-cache"})


class ProductImageView(HomeAssistantView):
    """상품 사진 올리기·받기: 카드가 hass.fetchWithAuth로 부른다(img src로는 HA 로그인을 못 실음). 서버 토큰은 HA 안에만."""

    url = "/api/food_archiver/product_image/{product_id}"
    name = "api:food_archiver:product_image"

    async def get(self, request, product_id: str):  # noqa: ANN001, ANN201
        if not re.fullmatch(r"[0-9a-f-]{36}", product_id):
            return self.json_message(tr(request.app[KEY_HASS], "상품 id가 맞지 않아요.", "Bad product id."), 400)
        try:
            status, body = await _coordinator(request.app[KEY_HASS]).request("GET", f"/products/{product_id}/image")
        except Exception as err:  # noqa: BLE001
            return self.json_message(str(err), 502)
        if status != 200 or not isinstance(body, bytes):
            return self.json_message(tr(request.app[KEY_HASS], "사진이 없어요.", "No photo."), 404)
        # 같은 상품 사진을 바꿔도 주소가 같아 브라우저 캐시를 쓰지 않게(카드는 메모리에 둠)
        return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

    async def post(self, request, product_id: str):  # noqa: ANN001, ANN201
        if not re.fullmatch(r"[0-9a-f-]{36}", product_id):
            return self.json_message(tr(request.app[KEY_HASS], "상품 id가 맞지 않아요.", "Bad product id."), 400)
        body = await request.read()
        if len(body) > MAX_IMAGE_BYTES:
            return self.json_message(tr(request.app[KEY_HASS], "1MB 이하 JPEG만 받아요.", "Only JPEGs up to 1 MB."), 413)
        hass = request.app[KEY_HASS]
        try:
            result = await _coordinator(hass).act("PUT", f"/products/{product_id}/image", data=body, headers={"Content-Type": "image/jpeg"})
        except ServiceValidationError as err:
            return self.json_message(str(err), 404)
        except Exception as err:  # noqa: BLE001 — 카드에 이유를 보여 준다
            return self.json_message(str(err), 502)
        return self.json(result)
