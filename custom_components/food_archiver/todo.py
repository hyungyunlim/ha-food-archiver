"""장보기 To-do: 가구 지역의 살 곳마다 하나(한국: 쿠팡·오아시스·한살림·컬리·코스트코·어디서든, 미국: Costco·Walmart·Target·Instacart·Anywhere), 서버 장보기와 양방향.

만들기 → POST /shopping, 체크 → bought, 체크 풀기 → planned, 이름 바꾸기 → text, 지우기 → cancelled.
24시간 안에 산 것은 완료 칸에 보인다(보드가 그만큼만 준다). 서버에서 더해진 것(패널 다 씀, MCP)은 다음 읽기에 나타난다.
"""

from __future__ import annotations

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FoodArchiverConfigEntry
from .const import CHANNELS, KR_CHANNELS
from .coordinator import FoodArchiverCoordinator
from .sensor import device_info


async def async_setup_entry(hass: HomeAssistant, entry: FoodArchiverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    channels = (entry.runtime_data.data.get("home") or {}).get("channels") or KR_CHANNELS
    async_add_entities(ShoppingList(entry.runtime_data, entry.entry_id, channel) for channel in channels if channel in CHANNELS)


class ShoppingList(CoordinatorEntity[FoodArchiverCoordinator], TodoListEntity):
    _attr_has_entity_name = True
    _attr_icon = "mdi:cart-outline"
    _attr_supported_features = TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.UPDATE_TODO_ITEM | TodoListEntityFeature.DELETE_TODO_ITEM

    def __init__(self, coordinator: FoodArchiverCoordinator, entry_id: str, channel: str) -> None:
        super().__init__(coordinator)
        self._channel = channel
        self._attr_translation_key = f"shopping_{channel}"
        self._attr_unique_id = f"{entry_id}_shopping_{channel}"
        self._attr_device_info = device_info(entry_id)
        self._attr_todo_items = self._items()

    def _items(self) -> list[TodoItem]:
        return [
            TodoItem(uid=s["id"], summary=s["name"], status=TodoItemStatus.COMPLETED if s["status"] == "bought" else TodoItemStatus.NEEDS_ACTION)
            for s in self.coordinator.data["shopping"]
            if s["channel"] == self._channel
        ]

    @callback
    def _handle_coordinator_update(self) -> None:
        self._attr_todo_items = self._items()
        super()._handle_coordinator_update()

    async def async_create_todo_item(self, item: TodoItem) -> None:
        await self.coordinator.act("POST", "/shopping", json={"text": item.summary, "channel": self._channel})

    async def async_update_todo_item(self, item: TodoItem) -> None:
        cur = next((i for i in self.todo_items or [] if i.uid == item.uid), None)
        patch: dict[str, str] = {}
        if item.status is not None and (cur is None or item.status != cur.status):
            patch["status"] = "bought" if item.status == TodoItemStatus.COMPLETED else "planned"
        if item.summary and (cur is None or item.summary != cur.summary):
            patch["text"] = item.summary
        if patch:
            await self.coordinator.act("PATCH", f"/shopping/{item.uid}", json=patch)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self.coordinator.act("PATCH", f"/shopping/{uid}", json={"status": "cancelled"})
