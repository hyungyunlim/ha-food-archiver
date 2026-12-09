"""센서(보드에서 계산): 곧 끝나는 재고(사흘 안, 목록은 속성), 떨어져 가는 재고, 확인 대기, 장보기(살 것), 재고(칸별 수는 속성),
만들 수 있는 레시피(오늘 뭐 해 먹지는 속성). 앱 홈의 묶음과 같은 기준."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FoodArchiverConfigEntry
from .const import DOMAIN, EXPIRING_DAYS
from .coordinator import FoodArchiverCoordinator

INBOX = "자리 미정"


def device_info(entry_id: str) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, entry_id)}, name="Food Archiver", manufacturer="Food Archiver", entry_type=DeviceEntryType.SERVICE)


def zone_names(board: dict[str, Any]) -> dict[str | None, str]:
    # 보관 장소(냉장고·팬트리·김치냉장고 …)마다 기둥과 칸. places가 없는 옛 서버면 layout(냉장고 하나).
    columns = [col for place in board.get("places") or [{"columns": board["layout"]}] for col in place["columns"]]
    names: dict[str | None, str] = {z["id"]: z["name"] for col in columns for z in col["zones"]}
    names[None] = INBOX
    return names


def expiring(board: dict[str, Any]) -> list[dict[str, Any]]:
    today = date.fromisoformat(board["today"])
    zones = zone_names(board)
    out = []
    for i in board["items"]:
        if not i["expires_at"]:
            continue
        left = (date.fromisoformat(i["expires_at"]) - today).days
        if left <= EXPIRING_DAYS:
            out.append(
                {
                    "id": i["id"],
                    "name": i["name"],
                    "zone": zones.get(i["zone_id"], INBOX),
                    "expires_at": i["expires_at"],
                    "days_left": left,
                    "estimated": i["expiry_source"] == "estimated",
                }
            )
    return out


def low(board: dict[str, Any]) -> list[dict[str, Any]]:
    zones = zone_names(board)
    return [{"id": i["id"], "name": i["name"], "zone": zones.get(i["zone_id"], INBOX)} for i in board["items"] if i["level"] == "low"]


def to_buy(board: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"name": s["name"], "channel": s["channel"]} for s in board["shopping"] if s["status"] in ("planned", "in_cart")]


@dataclass(frozen=True, kw_only=True)
class FoodSensorDescription(SensorEntityDescription):
    value: Callable[[dict[str, Any]], int | None]
    attrs: Callable[[dict[str, Any]], dict[str, Any]] = lambda d: {}


SENSORS = (
    FoodSensorDescription(
        key="expiring",
        translation_key="expiring",
        icon="mdi:food-off",
        value=lambda d: len(expiring(d)),
        attrs=lambda d: {"days": EXPIRING_DAYS, "items": expiring(d)},
    ),
    FoodSensorDescription(
        key="low",
        translation_key="low",
        icon="mdi:gauge-low",
        value=lambda d: len(low(d)),
        attrs=lambda d: {"items": low(d)},
    ),
    FoodSensorDescription(key="waiting", translation_key="waiting", icon="mdi:receipt-text-clock", value=lambda d: d["waiting_count"]),
    FoodSensorDescription(
        key="shopping",
        translation_key="shopping",
        icon="mdi:cart",
        value=lambda d: len(to_buy(d)),
        attrs=lambda d: {"items": to_buy(d)},
    ),
    FoodSensorDescription(
        key="stock",
        translation_key="stock",
        icon="mdi:fridge",
        value=lambda d: len(d["items"]),
        attrs=lambda d: {"zones": dict(Counter(zone_names(d).get(i["zone_id"], INBOX) for i in d["items"]))},
    ),
    # 레시피 요약은 coordinator가 보드에 얹는다. 아직 못 읽었으면(옛 서버 포함) 값 없음.
    FoodSensorDescription(
        key="recipes",
        translation_key="recipes",
        icon="mdi:chef-hat",
        value=lambda d: len(d["recipes"]["ready"]) if d.get("recipes") else None,
        attrs=lambda d: d.get("recipes") or {},
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: FoodArchiverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(FoodSensor(entry.runtime_data, entry.entry_id, description) for description in SENSORS)


class FoodSensor(CoordinatorEntity[FoodArchiverCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "개"
    entity_description: FoodSensorDescription

    def __init__(self, coordinator: FoodArchiverCoordinator, entry_id: str, description: FoodSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = device_info(entry_id)

    @property
    def native_value(self) -> int | None:
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.entity_description.attrs(self.coordinator.data)
