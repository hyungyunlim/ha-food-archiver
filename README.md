# Food Archiver for Home Assistant

The Home Assistant side of [Food Archiver](https://food.social-archive.org/?lang=en) (프리고 in Korea), the family fridge app: an integration that brings your fridge into Home Assistant, and an optional e-ink panel by the fridge that shows it.

[한국어](#한국어)

![The e-ink panel next to the fridge, showing the fridge list](images/panel-en.jpg)

## What you get

**The integration** (`custom_components/food_archiver`, installable from the Home Assistant Marketplace)

- Sensors: expiring soon, running low, stock, shopping list, recipes ready to cook, receipts waiting for confirmation.
- Shopping lists as Home Assistant to-do lists, one per store your household shops at, kept in sync both ways.
- A fridge map image entity and a dashboard card (`custom:food-archiver-card`) with each shelf and what is on it.
- Actions for automations: `food_archiver.used_up`, `low`, `discard`, `move`, `edit`, `add_shopping`, `rename_product`, and places and shelves.

**The panel** (`panel/`, optional): a 10.3" e-ink touch screen, the [Seeed reTerminal E1003](https://www.seeedstudio.com/reTerminal-E1003-p-6731.html) in the photos, that shows

- the fridge as a map or a list, soonest to expire first,
- each item, with Used up, Running low, Move and Throw out right on the screen,
- recipes you can make with what you have, and their steps in large type, with timers taken from the step text (the panel beeps and phones get a notification when one ends),
- the shopping list (the same list as the to-do lists above).

The Food Archiver server draws every screen in your household's language (English or Korean) whenever something changes; Home Assistant keeps them and handles taps at home, so moving between screens does not wait for the internet. Only taps that change something (Used up, Bought, a timer) go to the server.

| | | |
|---|---|---|
| ![Recipes you can make](images/recipes-en.jpg) | ![A cooking step with a running timer](images/step-en.jpg) | ![An item, with actions](images/item-en.jpg) |

## Install the integration

1. **Settings → Marketplace → Add from link**, enter `hyungyunlim/ha-food-archiver`, then open **Food Archiver** and select **Install** (Home Assistant 2026.11 and later; adding a link asks you to connect GitHub once).
   On 2026.9 or 2026.10, use HACS → ⋮ → **Custom repositories** (type **Integration**) and restart. Without either, copy `custom_components/food_archiver` to `/config/custom_components/` and restart.
2. The setup opens after installing (or **Settings → Devices & services → Add integration → Food Archiver**). Leave the token empty: the next screen shows a QR code.
3. In the Food Archiver app: **Settings → Connect a device**, and scan the QR code. Done.

The server address defaults to the Food Archiver service; change it with **Reconfigure** on the integration if you run your own. If the connection is removed in the app, Home Assistant asks you to re-authenticate and shows a new QR code.

New versions are published as GitHub releases and appear under **Settings → Updates** (the Marketplace checks repositories added from a link every 48 hours). Restart Home Assistant after updating; a repair offers to do it.

## Set up the panel (optional)

You need Home Assistant OS (or another install where Home Assistant can run `python3` shell commands), the ESPHome app (add-on), and the integration above.

1. **Home Assistant side.** Copy `panel/panel.py` to `/config/food_archiver/panel.py` and `panel/food_archiver.yaml` to `/config/packages/food_archiver.yaml`.
   Packages must be on in `configuration.yaml`:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
   Restart Home Assistant (or reload shell commands, timers, input booleans and automations).
   `panel.py` uses the integration's server address and token, and finds the address the panel should fetch screens from (this machine's LAN address, port 8123). To set any of these yourself, create `/config/food_archiver/settings.json`:
   ```json
   { "lan": "http://<HA-IP>:8123/local/food-archiver" }
   ```
   (`server` and `token` are also accepted.)
2. **Firmware.** Copy `panel/esphome/e1003-food-panel.yaml` and the `panel/esphome/components/` folder to `/config/esphome/`. Download [Noto Sans KR](https://fonts.google.com/noto/specimen/Noto+Sans+KR) and put its Regular and Bold faces in `/config/esphome/fonts/` as `NotoSansKR-Regular-full.ttf` and `NotoSansKR-Bold-full.ttf`. Add to `/config/esphome/secrets.yaml` (see `panel/esphome/secrets.yaml.example`):
   ```yaml
   wifi_ssid: "..."
   wifi_password: "..."
   e1003_food_panel_api_key: "..."   # any 32-byte base64 key, e.g. from the ESPHome dashboard
   food_archiver_panel_token: ""     # only used when a screen URL is https; leave empty
   ```
   Install it from the ESPHome dashboard (USB the first time, then over Wi-Fi) and add the device to Home Assistant when it is discovered. Keep the device name `e1003-food-panel`: the package's automations use it.
3. Press the panel's green button. It shows your fridge; settings (text size, start screen, timer sound, power source) are on the panel's **Settings** screen.

The firmware keeps Wi-Fi in light sleep and turns it off below 20 % battery (it then wakes every 30 minutes and on a touch); below 5 % it shows a "battery empty" screen and sleeps, checking every 10 minutes (or when you press the green button) whether it is plugged in again.

## Other screens and devices

The firmware and the screens are made for the reTerminal E1003 (10.3", 1872 × 1404, 16 grey levels), the panel in the photos. Want another screen size or device? [Open an issue](https://github.com/hyungyunlim/ha-food-archiver/issues) or send a pull request, and we will add more over time.

## Known limits

- The panel's own "battery empty" screen is in Korean for now. Entity names, the setup flow and the dashboard card follow Home Assistant's language (English or Korean); the panel's screens follow the household's language in the app.
- `panel.py` finds the LAN address on Home Assistant OS, where Home Assistant runs with host networking; elsewhere, set `lan` in `settings.json`.
- Up to three cooking timers run at once.

## Development

```bash
uv run --no-project --python 3.14 --with pytest-homeassistant==2026.12.2 python -m pytest tests -q -o asyncio_mode=auto -p no:respx
```

## License

MIT (see `LICENSE`), except `panel/esphome/components/it8951/`, a modified copy of ESPHome's `it8951` display component: its C++ files are GPL-3.0 and its Python files MIT, as in ESPHome (see the `NOTICE.md` there).

---

## 한국어

가족이 함께 보는 냉장고 앱 [프리고](https://food.social-archive.org/)의 Home Assistant 쪽입니다. 냉장고를 Home Assistant로 가져오는 통합과, 냉장고 옆에 두는 e-ink 패널(선택)이 들어 있습니다.

![냉장고 옆 e-ink 패널의 목록 화면](images/panel-ko.jpg)

### 들어 있는 것

**통합** (`custom_components/food_archiver`, Home Assistant 마켓플레이스로 설치)

- 센서: 곧 끝나요, 조금 남음, 재고, 장보기, 바로 만들 수 있는 레시피, 확인 대기 영수증.
- 장보기를 Home Assistant 할 일 목록으로: 가구가 장보는 곳마다 하나, 양쪽으로 맞춰짐.
- 냉장고 지도 이미지와 대시보드 카드(`custom:food-archiver-card`): 칸마다 무엇이 있는지.
- 자동화에 쓰는 동작: `food_archiver.used_up`, `low`, `discard`, `move`, `edit`, `add_shopping`, `rename_product`(상품 이름), 보관 장소·칸 고치기.

**패널** (`panel/`, 선택): 사진 속 10.3인치 e-ink 터치 화면 [Seeed reTerminal E1003](https://www.seeedstudio.com/reTerminal-E1003-p-6731.html)에

- 냉장고를 지도나 목록으로, 곧 끝나는 것부터,
- 품목마다 다 씀·조금 남음·이동·버림을 그 자리에서,
- 있는 재료로 만들 수 있는 레시피와 큰 글씨 요리 순서, 단계 글의 시간으로 타이머(끝나면 패널이 울리고 가족 폰에 알림),
- 장보기 목록(위 할 일 목록과 같은 목록).

화면은 무언가 바뀔 때마다 프리고 서버가 가구 언어(한국어·영어)로 미리 그리고, Home Assistant가 받아 두었다가 집 안에서 터치를 처리합니다. 화면을 오가는 데는 인터넷을 기다리지 않고, 데이터를 바꾸는 버튼(다 씀, 샀어요, 타이머)만 서버로 갑니다.

### 통합 설치

1. **설정 → 마켓플레이스 → 링크로 추가**에 `hyungyunlim/ha-food-archiver`를 넣고, **Food Archiver**를 열어 **설치**합니다(Home Assistant 2026.11부터. 링크로 추가할 때 GitHub 연결을 한 번 묻습니다).
   2026.9·2026.10에서는 HACS → ⋮ → **사용자 지정 저장소**(유형: Integration)로 설치하고 재시작합니다. 둘 다 없으면 `custom_components/food_archiver`를 `/config/custom_components/`로 복사하고 재시작합니다.
2. 설치하면 설정 화면이 열립니다(또는 **설정 → 기기 및 서비스 → 통합 추가 → Food Archiver**). 토큰 칸은 비워 두면 다음 화면에 QR이 나옵니다.
3. 프리고 앱의 **설정 → 기기 연결**에서 그 QR을 찍으면 끝입니다.

서버 주소는 프리고 서비스가 기본값이고, 통합의 **재구성**으로 바꿉니다. 앱에서 연결을 끊으면 HA가 재인증을 묻고 새 QR을 보여 줍니다.

새 버전은 GitHub 릴리스로 내고, **설정 → 업데이트**에 나옵니다(마켓플레이스는 링크로 더한 저장소를 48시간마다 확인). 업데이트한 뒤 HA를 재시작합니다(수리 알림이 재시작을 대신해 줍니다).

### 패널 설치(선택)

Home Assistant OS(또는 셸 명령으로 `python3`를 돌릴 수 있는 설치), ESPHome 앱(애드온), 위의 통합이 있어야 합니다.

1. **HA 쪽.** `panel/panel.py`를 `/config/food_archiver/panel.py`로, `panel/food_archiver.yaml`을 `/config/packages/food_archiver.yaml`로 복사합니다. `configuration.yaml`에 `homeassistant: packages: !include_dir_named packages`가 있어야 합니다. HA를 재시작합니다(또는 셸 명령·타이머·입력 불리언·자동화 다시 읽기).
   `panel.py`는 통합의 서버 주소와 토큰을 쓰고, 패널이 화면을 받으러 올 주소(이 기기의 공유기 쪽 주소, 포트 8123)를 스스로 찾습니다. 직접 정하려면 `/config/food_archiver/settings.json`에 `{"lan": "http://<HA-IP>:8123/local/food-archiver"}`처럼 적습니다(`server`, `token`도 받음).
2. **펌웨어.** `panel/esphome/e1003-food-panel.yaml`과 `panel/esphome/components/` 폴더를 `/config/esphome/`에 복사하고, [Noto Sans KR](https://fonts.google.com/noto/specimen/Noto+Sans+KR)의 Regular·Bold를 `/config/esphome/fonts/`에 `NotoSansKR-Regular-full.ttf`, `NotoSansKR-Bold-full.ttf`로 둡니다. `/config/esphome/secrets.yaml`에 `wifi_ssid`, `wifi_password`, `e1003_food_panel_api_key`, `food_archiver_panel_token`(비워 둬도 됨)을 더합니다(`panel/esphome/secrets.yaml.example`). ESPHome 대시보드에서 설치(처음은 USB, 그다음은 와이파이)하고, 발견된 기기를 HA에 더합니다. 기기 이름 `e1003-food-panel`은 그대로 둡니다(패키지 자동화가 씀).
3. 패널의 초록 버튼을 누르면 우리 집 냉장고가 뜹니다. 글자 크기·처음 화면·타이머 소리·전원은 패널의 **설정** 화면에 있습니다.

배터리로 쓸 때 펌웨어는 와이파이를 얕게 재우고, 20% 아래에서는 와이파이를 끄고 30분마다·누를 때만 붙습니다. 5% 아래에서는 "배터리가 다 됐어요" 화면을 띄우고 깊이 자다가 10분마다(또는 초록 버튼으로) 전원이 꽂혔는지 봅니다.

### 다른 화면·기기

펌웨어와 화면은 사진 속 패널인 reTerminal E1003(10.3인치, 1872 × 1404, 16단계 회색)에 맞춰 만들었습니다. 다른 화면 크기나 기기도 쓰고 싶다면 [이슈](https://github.com/hyungyunlim/ha-food-archiver/issues)로 알려 주시거나 PR을 보내 주세요. 하나씩 더해 가겠습니다.

### 알아 둘 것

- 패널이 직접 그리는 "배터리가 다 됐어요" 화면은 아직 한국어만 있습니다. 엔터티 이름과 설정 화면, 대시보드 카드는 HA 언어를, 패널 화면은 앱의 가구 언어를 따릅니다.
- `panel.py`가 주소를 스스로 찾는 것은 HA가 호스트 네트워크로 도는 Home Assistant OS에서입니다. 그 밖에는 `settings.json`에 `lan`을 적어 주세요.
- 요리 타이머는 동시에 셋까지입니다.

### 라이선스

MIT(`LICENSE`). 단 `panel/esphome/components/it8951/`은 ESPHome `it8951` 디스플레이 컴포넌트를 고친 사본이라 ESPHome과 같이 C++ 파일은 GPL-3.0, 파이썬 파일은 MIT입니다(그 폴더의 `NOTICE.md`).
