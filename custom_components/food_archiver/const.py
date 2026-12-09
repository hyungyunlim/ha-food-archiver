"""Food Archiver 상수."""

from datetime import timedelta
from typing import Any

DOMAIN = "food_archiver"
CONF_URL = "url"
CONF_TOKEN = "token"
DEFAULT_URL = "https://food-archiver.hyungyun-lim.workers.dev"
SCAN_INTERVAL = timedelta(seconds=30)  # 보드는 ETag로 읽어 바뀐 게 없으면 304(본문 없음)
EVENT_CHANGED = "food_archiver_changed"  # 패키지 자동화가 받아 패널 화면을 다시 받음(panel.py sync)
# 서버 src/regions.ts SHOP_CHANNELS와 같게(모든 지역). 채널을 더하면 strings.json·translations의 todo 이름도.
# 장보기 To-do는 보드의 home.channels(그 가구 지역의 목록)만큼 만든다. 옛 서버(home.channels 없음)면 한국 목록.
CHANNELS = {"coupang": "쿠팡", "oasis": "오아시스", "hansalim": "한살림", "kurly": "컬리", "costco": "코스트코", "walmart": "월마트", "target": "타겟", "instacart": "인스타카트", "any": "어디서든"}
KR_CHANNELS = ["coupang", "oasis", "hansalim", "kurly", "costco", "any"]
EXPIRING_DAYS = 3
RECIPES_INTERVAL = timedelta(minutes=10)  # 레시피 요약(GET /recipes): 보드가 바뀔 때, 그리고 이만큼마다(레시피 저장은 보드를 안 바꿈)
# 서버가 409로 거절하는 까닭(보관 장소·칸 고치기). 앱 places.tsx의 문구와 같게. (한국어, 영어)
REASONS = {
    "name_taken": ("같은 이름이 이미 있어요.", "That name is already taken."),
    "zone_name_taken": ("칸 이름이 다른 장소와 겹쳐요. 장소 이름을 다르게 해 주세요.", "A shelf name clashes with another place. Give this place a different name."),
    "zone_not_empty": ("재고가 있어서 지울 수 없어요. 먼저 다른 칸으로 옮기거나 다 씀으로 비워 주세요.", "It still holds items, so it can't be deleted. Move them to another shelf or mark them used up first."),
    "zone_in_review": ("확인 대기 중인 영수증이 이 칸을 가리키고 있어요. 먼저 확정하거나 취소해 주세요.", "A receipt waiting for review points to this shelf. Confirm or cancel it first."),
    "primary_place": ("첫 장소는 지울 수 없어요(냉장고 패널이 이 장소를 그려요).", "The first place can't be deleted (the fridge panel draws it)."),
}


def tr(hass: Any, ko: str, en: str) -> str:
    """HA에 보이는 오류 문구: HA 언어(hass.config.language)가 한국어면 한국어, 그 밖이면 영어."""
    return ko if (hass.config.language or "").startswith("ko") else en
