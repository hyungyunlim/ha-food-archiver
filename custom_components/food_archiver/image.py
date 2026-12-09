"""냉장고 지도 이미지: 패널이 띄우는 지도와 같은 그림(PNG). 밖에서 HA 앱으로 보기.

보드가 바뀌면 image_last_updated만 바꿔 두고, 실제 PNG는 누가 볼 때 받는다(지금 지도 id가 그대로면 받아 둔 것).
"""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import FoodArchiverConfigEntry
from .coordinator import FoodArchiverCoordinator
from .sensor import device_info


async def async_setup_entry(hass: HomeAssistant, entry: FoodArchiverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PanelMap(hass, entry.runtime_data, entry.entry_id)])


class PanelMap(CoordinatorEntity[FoodArchiverCoordinator], ImageEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "panel_map"
    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, coordinator: FoodArchiverCoordinator, entry_id: str) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, hass)
        self._attr_unique_id = f"{entry_id}_panel_map"
        self._attr_device_info = device_info(entry_id)
        self._version = coordinator.data["version"]
        self._attr_image_last_updated = dt_util.utcnow()
        self._map_id: str | None = None
        self._png: bytes | None = None

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.data["version"] != self._version:
            self._version = self.coordinator.data["version"]
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        status, manifest = await self.coordinator.request("GET", "/panel/manifest")
        map_id = manifest.get("map") if status == 200 and isinstance(manifest, dict) else None
        if map_id and (map_id != self._map_id or self._png is None):
            status, png = await self.coordinator.request("GET", f"/panel/screens/{map_id}.png")
            if status == 200 and isinstance(png, bytes):  # 화면 SVG는 응답 뒤에 올라가 잠깐 없을 수 있음 → 받아 둔 것
                self._map_id, self._png = map_id, png
        return self._png
