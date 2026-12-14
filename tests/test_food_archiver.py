"""통합을 진짜 HA(집과 같은 판) 안에서 띄워 보는 확인. 서버는 가짜(aioclient_mock).

돌리기(ha/ 에서, HA를 재시작하지 않고 통합 코드를 확인하는 자리):
  uv run --no-project --python 3.14 --with pytest-homeassistant==2026.12.2 \
    python -m pytest tests -q -o asyncio_mode=auto -p no:respx
pytest-homeassistant는 HA 코어가 내는 시험 패키지라 HA와 같은 번호를 쓴다(집 HA를 올리면 같이 올림).
"""

import hashlib
from unittest.mock import patch

import pytest
import voluptuous as vol
from pytest_homeassistant.common import MockConfigEntry, async_capture_events, mock_component

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

# 여기서 먼저 불러야 HA가 시험용 설정 폴더의 custom_components 대신 이 저장소 것을 쓴다(python -m pytest로 ha/가 경로에 있음).
from custom_components.food_archiver.const import DOMAIN

URL = "https://food.test"
JS = "custom_components.food_archiver.add_extra_js_url"

FRIDGE = [
    {"title": "냉동실", "kind": "freezer", "door": False, "zones": [{"id": "z-frz", "name": "냉동 선반 1"}]},
    {"title": "냉장실", "kind": "fridge", "door": False, "zones": [{"id": "z-frg", "name": "냉장 선반 1"}]},
]
PANTRY = [{"title": "선반", "kind": "room", "door": False, "zones": [{"id": "z-pan", "name": "팬트리 선반 1"}]}]


def item(id: str, zone: str | None, expires: str | None = None, level: str | None = None) -> dict:
    return {"id": id, "product_id": f"p-{id}", "name": f"품목 {id}", "zone_id": zone, "quantity": 1, "unit": None, "level": level,
            "expires_at": expires, "expiry_source": "estimated" if expires else None, "purchased_at": "2026-11-14", "store": "쿠팡", "has_image": False}  # fmt: skip


BOARD = {
    "version": "v1",
    "today": "2026-11-16",
    "layout": FRIDGE,
    "places": [{"id": "pl-1", "name": "냉장고", "template": "side_by_side", "columns": FRIDGE}, {"id": "pl-2", "name": "팬트리", "template": "pantry", "columns": PANTRY}],
    "items": [item("a", "z-frg", "2026-11-17"), item("b", "z-pan", level="low"), item("c", None, "2026-12-30")],
    "shopping": [
        {"id": "s1", "name": "우유", "channel": "kurly", "status": "planned"},
        {"id": "s2", "name": "휴지", "channel": "costco", "status": "bought"},
        {"id": "s3", "name": "두부", "channel": "any", "status": "in_cart"},
    ],
    "waiting_count": 1,
}
RECIPES = {
    "today": "2026-11-16",
    "pending": [],
    "items": [
        {"id": "r1", "title": "무 참치 솥밥", "total": 3, "have": 1, "missing": ["무", "쪽파"], "expiring": []},
        {"id": "r2", "title": "두부조림", "total": 2, "have": 2, "missing": [], "expiring": ["두부"]},
    ],
    "picks": ["r2"],
}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """custom_components/ 아래 통합을 읽게 한다."""


JSON = {"Content-Type": "application/json"}


async def setup(hass, aioclient_mock, board=BOARD, recipes=RECIPES) -> MockConfigEntry:
    aioclient_mock.get(f"{URL}/board", json=board, headers={**JSON, "ETag": '"v1"'})
    aioclient_mock.get(f"{URL}/recipes", json=recipes or {"error": "not_found"}, status=200 if recipes else 404, headers=JSON)
    mock_component(hass, "frontend")  # 프런트엔드 꾸러미 없이: 카드 등록만 가로챈다
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL, "token": "t"})
    entry.add_to_hass(hass)
    with patch(JS) as add_js:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert add_js.call_args[0][1].startswith("/food_archiver/food-archiver-card.js?v=")
    return entry


def state(hass, entry, platform: str, key: str):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id, key
    return hass.states.get(entity_id)


async def test_entities(hass, aioclient_mock, hass_ws_client):
    entry = await setup(hass, aioclient_mock)

    expiring = state(hass, entry, "sensor", "expiring")
    assert expiring.state == "1"
    assert expiring.attributes["items"][0] | {"zone": "냉장 선반 1", "days_left": 1, "estimated": True} == expiring.attributes["items"][0]
    low = state(hass, entry, "sensor", "low")
    assert (low.state, low.attributes["items"]) == ("1", [{"id": "b", "name": "품목 b", "zone": "팬트리 선반 1"}])  # 둘째 장소의 칸 이름
    assert state(hass, entry, "sensor", "stock").attributes["zones"] == {"냉장 선반 1": 1, "팬트리 선반 1": 1, "자리 미정": 1}
    assert state(hass, entry, "sensor", "waiting").state == "1"
    assert state(hass, entry, "sensor", "shopping").state == "2"  # 살 것 + 장바구니에 담은 것
    recipes = state(hass, entry, "sensor", "recipes")
    assert recipes.state == "1"  # 재료가 다 있는 것
    assert recipes.attributes["saved"] == 2
    assert recipes.attributes["picks"] == [{"id": "r2", "title": "두부조림", "missing": [], "expiring": ["두부"]}]

    # 채널마다 To-do 하나(상태 = 아직 살 것). 컬리·코스트코 포함
    todo = {c: state(hass, entry, "todo", f"shopping_{c}").state for c in ("coupang", "oasis", "hansalim", "kurly", "costco", "any")}
    assert todo == {"coupang": "0", "oasis": "0", "hansalim": "0", "kurly": "1", "costco": "0", "any": "1"}

    assert er.async_get(hass).async_get_entity_id("todo", DOMAIN, f"{entry.entry_id}_shopping_walmart") is None  # 한국 가구(옛 보드: home 없음)는 미국 살 곳이 없음

    # 카드가 받는 보드에 레시피 요약이 같이 간다
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "food_archiver/board"})
    board = (await ws.receive_json())["result"]
    assert board["places"][1]["name"] == "팬트리" and board["recipes"]["ready"][0]["title"] == "두부조림"


async def test_old_server(hass, aioclient_mock):
    """장소·레시피를 모르는 옛 서버: layout으로 칸 이름, 레시피 센서는 값 없음."""
    old = {k: v for k, v in BOARD.items() if k != "places"}
    entry = await setup(hass, aioclient_mock, board=old, recipes=None)
    assert state(hass, entry, "sensor", "stock").attributes["zones"] == {"냉장 선반 1": 1, "자리 미정": 2}
    assert state(hass, entry, "sensor", "recipes").state == "unknown"


async def test_services(hass, aioclient_mock):
    await setup(hass, aioclient_mock)
    aioclient_mock.patch(f"{URL}/stock/a", json={"changed": True}, headers=JSON)
    aioclient_mock.post(f"{URL}/shopping", json={"id": "s9"}, headers=JSON)
    aioclient_mock.patch(f"{URL}/products/p-a", json={"id": "p-a", "name": "두부 한 모"}, headers=JSON)
    events = async_capture_events(hass, "food_archiver_changed")

    async def call(service: str, **data):
        aioclient_mock.mock_calls.clear()
        await hass.services.async_call(DOMAIN, service, data, blocking=True)
        method, url, body, _ = aioclient_mock.mock_calls[0]
        return method, url.path, body

    assert await call("edit", item_id="a", expires_at="2026-12-01") == ("PATCH", "/stock/a", {"expires_at": "2026-12-01"})
    assert await call("edit", item_id="a", expires_at=None, quantity=2) == ("PATCH", "/stock/a", {"expires_at": None, "quantity": 2})
    assert await call("add_shopping", product_id="p-a", channel="kurly") == ("POST", "/shopping", {"product_id": "p-a", "channel": "kurly"})
    assert await call("add_shopping", text="두부") == ("POST", "/shopping", {"text": "두부", "channel": "any"})
    # 상품 이름(카드 시트의 연필): 앞뒤 공백은 떼고 상품 PATCH로
    assert await call("rename_product", product_id="p-a", name="  두부 한 모 ") == ("PATCH", "/products/p-a", {"name": "두부 한 모"})
    assert len(events) == 5  # 동작마다 패널에 다시 받으라고 알림
    bad = (("edit", {"item_id": "a"}), ("add_shopping", {"channel": "any"}), ("add_shopping", {"text": "x", "channel": "emart"}),
           ("rename_product", {"product_id": "p-a", "name": "   "}), ("rename_product", {"name": "두부"}), ("rename_product", {"product_id": "p-a", "name": "가" * 101}))  # fmt: skip
    for service, data in bad:
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, service, data, blocking=True)


async def test_refresh(hass, aioclient_mock):
    """304면 같은 보드 그대로(엔티티를 안 깨움), 레시피는 보드가 바뀔 때만 다시 읽는다."""
    entry = await setup(hass, aioclient_mock)
    coordinator = entry.runtime_data
    before = coordinator.data
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/board", status=304)
    aioclient_mock.get(f"{URL}/recipes", json={**RECIPES, "picks": []}, headers=JSON)
    await coordinator.async_refresh()
    assert coordinator.data is before
    assert [(m, u.path, h.get("If-None-Match")) for m, u, _, h in aioclient_mock.mock_calls] == [("GET", "/board", '"v1"')]

    # 레시피 읽을 때가 되면 304여도 읽고, 달라졌으면 새 보드로
    coordinator._recipes_due = 0  # noqa: SLF001
    await coordinator.async_refresh()
    assert coordinator.data["recipes"]["picks"] == [] and coordinator.data["items"] == before["items"]


async def test_places(hass, aioclient_mock, hass_ws_client):
    """보관 장소·칸 서비스가 보내는 요청, 서버가 막는 까닭(409)을 사람 말로, 카드용 조회."""
    await setup(hass, aioclient_mock)
    aioclient_mock.post(f"{URL}/places", json={"id": "p9", "name": "팬트리"}, status=201, headers=JSON)
    aioclient_mock.patch(f"{URL}/places/p9", json={"ok": True}, headers=JSON)
    aioclient_mock.delete(f"{URL}/places/p9", json={"ok": True}, headers=JSON)
    aioclient_mock.post(f"{URL}/places/p9/zones", json={"id": "z9", "name": "팬트리 선반 5", "kind": "room"}, status=201, headers=JSON)
    aioclient_mock.patch(f"{URL}/zones/z9", json={"ok": True}, headers=JSON)
    aioclient_mock.delete(f"{URL}/zones/z9", json={"error": "zone_not_empty"}, status=409, headers=JSON)
    aioclient_mock.delete(f"{URL}/places/p1", json={"error": "primary_place"}, status=409, headers=JSON)

    async def call(service: str, **data):
        aioclient_mock.mock_calls.clear()
        await hass.services.async_call(DOMAIN, service, data, blocking=True)
        method, url, body, _ = aioclient_mock.mock_calls[0]
        return method, url.path, body

    assert await call("add_place", template="pantry", name=" 팬트리 ") == ("POST", "/places", {"template": "pantry", "name": "팬트리"})
    assert await call("add_place", template="kimchi") == ("POST", "/places", {"template": "kimchi"})
    assert await call("rename_place", place_id="p9", name="다용도실") == ("PATCH", "/places/p9", {"name": "다용도실"})
    assert await call("remove_place", place_id="p9") == ("DELETE", "/places/p9", None)
    assert await call("add_zone", place_id="p9", name="팬트리 선반 5", column="선반") == ("POST", "/places/p9/zones", {"name": "팬트리 선반 5", "col": "선반"})
    assert (await call("add_zone", place_id="p9", name="냉동 칸", column="냉동", kind="freezer"))[2] == {"name": "냉동 칸", "col": "냉동", "kind": "freezer"}
    assert await call("rename_zone", zone_id="z9", name="맨 위") == ("PATCH", "/zones/z9", {"name": "맨 위"})

    # 까닭은 HA 언어로: 시험 HA는 영어, 한국어로 바꾸면 한국어
    with pytest.raises(ServiceValidationError, match="still holds items"):
        await hass.services.async_call(DOMAIN, "remove_zone", {"zone_id": "z9"}, blocking=True)
    hass.config.language = "ko"
    with pytest.raises(ServiceValidationError, match="재고가 있어서"):
        await hass.services.async_call(DOMAIN, "remove_zone", {"zone_id": "z9"}, blocking=True)
    with pytest.raises(ServiceValidationError, match="첫 장소"):
        await hass.services.async_call(DOMAIN, "remove_place", {"place_id": "p1"}, blocking=True)
    for service, data in (("remove_place", {"place_id": "../family"}), ("rename_zone", {"zone_id": "z9", "name": "  "}), ("add_zone", {"place_id": "p9", "name": "x", "column": "선반", "kind": "attic"})):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, service, data, blocking=True)

    # 카드의 보관 장소 화면이 읽는 것: 서버 GET /places 그대로
    places = {"places": [{"id": "p1", "name": "냉장고", "template": "side_by_side", "columns": []}], "templates": [{"key": "pantry", "label": "팬트리 선반 (실온)", "name": "팬트리"}]}
    aioclient_mock.get(f"{URL}/places", json=places, headers=JSON)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "food_archiver/places"})
    assert (await ws.receive_json())["result"] == places


async def test_card(hass, aioclient_mock, hass_client_no_auth):
    """카드 JS는 로그인 없이, 받을 때마다 다시 묻게(no-cache) 내준다. 안 바뀌었으면 304."""
    await setup(hass, aioclient_mock)
    client = await hass_client_no_auth()
    r = await client.get("/food_archiver/food-archiver-card.js?v=1")
    assert (r.status, r.headers["Cache-Control"]) == (200, "no-cache")
    assert "javascript" in r.headers["Content-Type"] and "customElements.define('food-archiver-card'" in await r.text()
    again = await client.get("/food_archiver/food-archiver-card.js?v=1", headers={"If-None-Match": r.headers["ETag"]})
    assert again.status == 304


SETUP = "custom_components.food_archiver.async_setup"
SETUP_ENTRY = "custom_components.food_archiver.async_setup_entry"
PAIR = {"id": "s1", "code": "ABCDEF", "display_code": "ABC-DEF", "url": f"{URL}/pair/ABCDEF", "poll_ms": 3000, "expires_at": "2026-12-08T00:05:00.000Z"}


async def _start_flow(hass, url=URL):
    if "frontend" not in hass.config.components:
        mock_component(hass, "frontend")  # 통합의 의존(프런트엔드 꾸러미 없이)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(r["flow_id"], {"url": f"{url}/"})


async def test_config_flow_pair(hass, aioclient_mock):
    """토큰 칸을 비우면 앱으로 QR 연결: 토큰의 해시만 보내고, 앱이 승인한 뒤 누르면 그 토큰으로 추가된다."""
    aioclient_mock.post(f"{URL}/pair", json=PAIR, status=201, headers=JSON)
    aioclient_mock.post(f"{URL}/pair/status", json={"status": "pending", "expires_at": PAIR["expires_at"]}, headers=JSON)
    r = await _start_flow(hass)
    assert (r["step_id"], r["description_placeholders"]) == ("pair", {"code": "ABC-DEF"})
    assert next(iter(r["data_schema"].schema.values())).config["data"] == f"{URL}/pair/ABCDEF"
    method, url, sent, _ = aioclient_mock.mock_calls[0]
    assert (method, str(url), set(sent)) == ("POST", f"{URL}/pair", {"token_hash", "kind"})
    # 앱에서 아직 승인하지 않았으면 같은 QR을 다시 보인다
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert (r["step_id"], r["errors"]) == ("pair", {"base": "pair_pending"})
    assert len([c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/pair")]) == 1
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{URL}/pair/status", json={"status": "approved", "household": "우리집", "member": None}, headers=JSON)
    aioclient_mock.get(f"{URL}/board", json=BOARD, headers=JSON)
    with patch(SETUP, return_value=True), patch(SETUP_ENTRY, return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    token = r["data"]["token"]
    assert r["data"]["url"] == URL and token.startswith("fa_") and len(token) > 40
    # 서버에는 해시만 갔고, 보드는 그 토큰으로 확인했다
    assert sent == {"token_hash": hashlib.sha256(token.encode()).hexdigest(), "kind": "ha"}
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == f"Bearer {token}"


async def test_config_flow_pair_expired_and_down(hass, aioclient_mock):
    """5분이 지나면 새 QR, 서버가 연결을 모르면(옛 서버·꺼짐) 첫 화면으로 돌아가 알린다."""
    aioclient_mock.post(f"{URL}/pair", json=PAIR, status=201, headers=JSON)
    aioclient_mock.post(f"{URL}/pair/status", json={"status": "expired"}, headers=JSON)
    r = await _start_flow(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert (r["step_id"], r["errors"]) == ("pair", {"base": "pair_expired"})
    assert len([c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/pair")]) == 2
    aioclient_mock.clear_requests()
    aioclient_mock.post("https://old.test/pair", json={"error": "not_found"}, status=404, headers=JSON)
    r = await _start_flow(hass, "https://old.test")
    assert (r["step_id"], r["errors"]) == ("user", {"base": "cannot_connect"})


async def test_config_flow_token(hass, aioclient_mock):
    """토큰을 넣으면 예전처럼 보드로 확인하고 추가한다."""
    aioclient_mock.get(f"{URL}/board", status=401)
    mock_component(hass, "frontend")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": URL, "token": " bad "})
    assert (r["step_id"], r["errors"]) == ("user", {"base": "invalid_auth"})
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/board", json=BOARD, headers=JSON)
    with patch(SETUP, return_value=True), patch(SETUP_ENTRY, return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": URL, "token": " good "})
    assert (r["type"], r["data"]) == (FlowResultType.CREATE_ENTRY, {"url": URL, "token": "good"})


async def test_reauth_by_qr(hass, aioclient_mock):
    """앱에서 이 HA를 끊어 서버가 401을 주면 HA가 재인증을 띄우고, QR로 다시 이으면 같은 항목의 토큰만 바뀐다(센서는 그대로)."""
    entry = await setup(hass, aioclient_mock)
    entity_id = state(hass, entry, "sensor", "stock").entity_id
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/board", status=401)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert (flow["context"]["source"], flow["step_id"]) == ("reauth", "reauth_confirm")
    r = await hass.config_entries.flow.async_configure(flow["flow_id"])  # 첫 화면
    assert (r["step_id"], r["description_placeholders"]["url"]) == ("reauth_confirm", URL)
    assert list(r["data_schema"].schema) == ["token"]  # 주소는 그대로
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{URL}/pair", json=PAIR, status=201, headers=JSON)
    r = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert r["step_id"] == "pair"
    aioclient_mock.post(f"{URL}/pair/status", json={"status": "approved", "household": "우리집", "member": None}, headers=JSON)
    aioclient_mock.get(f"{URL}/board", json=BOARD, headers={**JSON, "ETag": '"v2"'})
    aioclient_mock.get(f"{URL}/recipes", json=RECIPES, headers=JSON)
    with patch(JS):
        r = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done()
    assert (r["type"], r["reason"]) == (FlowResultType.ABORT, "reauth_successful")
    assert entry.data["url"] == URL and entry.data["token"].startswith("fa_")
    assert entry.state.value == "loaded" and state(hass, entry, "sensor", "stock").entity_id == entity_id
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == f"Bearer {entry.data['token']}"


async def test_reconfigure(hass, aioclient_mock):
    """재구성: 주소를 바꾸거나(다른 항목의 주소면 막음) 토큰을 넣어 같은 항목을 고친다."""
    mock_component(hass, "frontend")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=URL, data={"url": URL, "token": "old"})
    entry.add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, unique_id="https://other.test", data={"url": "https://other.test", "token": "x"}).add_to_hass(hass)
    r = await entry.start_reconfigure_flow(hass)
    assert r["step_id"] == "reconfigure"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": "https://other.test/", "token": "t2"})
    assert (r["type"], r["reason"]) == (FlowResultType.ABORT, "already_configured")
    aioclient_mock.get("https://new.test/board", json=BOARD, headers=JSON)
    r = await entry.start_reconfigure_flow(hass)
    with patch(SETUP_ENTRY, return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": "https://new.test/", "token": " t2 "})
        await hass.async_block_till_done()
    assert (r["type"], r["reason"]) == (FlowResultType.ABORT, "reconfigure_successful")
    assert (entry.unique_id, dict(entry.data)) == ("https://new.test", {"url": "https://new.test", "token": "t2"})
    # 주소는 그대로 두고 QR로 새로 이을 수도 있다(이미 있는 자기 주소라고 막지 않음)
    aioclient_mock.post("https://new.test/pair", json=PAIR, status=201, headers=JSON)
    r = await entry.start_reconfigure_flow(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": "https://new.test"})
    assert r["step_id"] == "pair"


async def test_todo_lists_follow_the_household_region(hass, aioclient_mock):
    """보드의 home.channels(가구 지역의 살 곳)만큼 장보기 To-do를 만든다: 미국 가구는 Costco·Walmart·Target·Instacart·Anywhere."""
    us = {**BOARD, "home": {"region": "us", "lang": "en", "channels": ["costco", "walmart", "target", "instacart", "any"]}, "shopping": [{"id": "s9", "name": "Eggs", "channel": "target", "status": "planned"}]}
    entry = await setup(hass, aioclient_mock, board=us)
    ids = {c: er.async_get(hass).async_get_entity_id("todo", DOMAIN, f"{entry.entry_id}_shopping_{c}") for c in ("coupang", "costco", "walmart", "target", "instacart", "any")}
    assert ids["coupang"] is None and all(ids[c] for c in ("costco", "walmart", "target", "instacart", "any"))
    assert state(hass, entry, "todo", "shopping_target").state == "1"
