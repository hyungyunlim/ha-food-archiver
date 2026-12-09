#!/usr/bin/env python3
"""Food Archiver 냉장고 패널(E1003) ↔ 서버. HA shell_command가 부른다(표준 라이브러리만).

패널이 Workers에서 직접 화면을 받으면 수십 초가 걸려서(docs/p1-plan.md "M0 남은 확인"),
서버가 미리 그린 화면 묶음을 HA가 받아 두고 터치를 집 안에서 처리한다.

  python3 panel.py sync            서버 manifest와 화면을 받아 둠. 바뀌었으면 지도 주소를 출력
  python3 panel.py hit URL X Y     터치(집 안에서만): "show 주소" 또는 "post x y w h"(서버로 갈 버튼 자리)
  python3 panel.py post URL X Y    그 버튼의 서버 동작을 하고 결과 화면 주소를 출력
  python3 panel.py map             지금 지도 주소(패널이 다시 켜졌을 때)
  python3 panel.py button NAME URL 본체 버튼: green = 서버 묶음을 다시 확인하고 지도, right/left = 목록 화면의 다음·이전 쪽,
                                   wake = 절전 모드에서 깨어나 붙음(green과 같되 지금 띄운 것이 이미 지도면 출력 안 함)
  python3 panel.py rang SLOT       HA 타이머(timer.food_archiver_panel_SLOT)가 끝남: 끝남 화면 주소를 출력하고 서버에 알림
  python3 panel.py powerlost [PCT] 패널이 USB 전원을 잃고 내장 배터리로 돎(PCT = 배터리 표시). 서버가 설정의 전원을 보고 가족 폰에 알림
  python3 panel.py powerback [PCT] 끊김을 알린 뒤 전원이 다시 들어옴. 같은 식으로 알림
  python3 panel.py battery low|off [PCT]  패널 배터리가 떨어져 절전 모드로 바뀜(low)·꺼짐(off). 서버가 가족 폰에 알림(전원 설정과 상관없이)

화면 사각형은 {show: 화면 id}(받아 둔 화면을 바로) 또는 {post: 동작}(서버에 보내고 결과 화면).
레시피 화면의 ◀(사각형에 back)는 그 레시피를 연 목록(거르기 탭·쪽)으로 간다: 레시피 목록에서 누를 때마다 그 목록을 적어 둔다.
품목 상세·다 씀·버림 확인·장보기 화면도 묶음에 미리 들어 있어, 서버로 가는 건 데이터를 바꾸는 마지막 버튼뿐이다.
요리 순서의 타이머: 서버는 묶음의 timers에 끝나는 때와 끝남 화면만 적고, 시간은 HA 타이머가 잰다. post가 화면 주소 다음 줄에
"timer 자리 초"(시작) · "timer 자리 0"(취소·확인)을 출력하면 자동화가 그 HA 타이머를 돌리고, 끝나면 rang을 부른다.
부저: 설정 화면의 타이머 소리(묶음의 sound)를 세기로 바꿔 "beep 세기" 줄로 출력한다(rang, 그리고 설정에서 소리를 바꿨을 때 들려 주려고 post).
"""
import base64
import glob
import gzip
import json
import os
import sys
import http.client
import socket
import time
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))  # /config/food_archiver
WWW = '/config/www/food-archiver'  # /local/food-archiver 로 열림(로그인 없이). 화면 파일 이름은 추측할 수 없는 id


def _json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# 설정(모두 선택): settings.json {"server": "https://…", "token": "…", "lan": "http://<HA 주소>:8123/local/food-archiver"}.
# 없으면 서버 주소·토큰은 Food Archiver 통합(앱 설정 → [기기 연결]의 QR로 이은 것)의 것을, 토큰은 token 파일(예전 설치)이 있으면 그것을 먼저.
# LAN: 패널이 받아 둔 화면을 받으러 올 HA 주소. HA 코어는 HAOS에서 호스트 네트워크로 돌아 제 주소를 안다(공유기 쪽 IPv4, 포트 8123).
SETTINGS = _json(os.path.join(HERE, 'settings.json'))
_entry = next((e['data'] for e in _json('/config/.storage/core.config_entries').get('data', {}).get('entries', []) if e.get('domain') == 'food_archiver' and not e.get('disabled_by')), {})
HOST = urlparse(SETTINGS.get('server') or _entry.get('url') or 'https://food-archiver.hyungyun-lim.workers.dev').netloc


def _lan():
    if SETTINGS.get('lan'):
        return SETTINGS['lan'].rstrip('/')
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))  # UDP라 보내는 것은 없다: 밖으로 나갈 인터페이스의 주소만 고른다
        return f'http://{s.getsockname()[0]}:8123/local/food-archiver'
    finally:
        s.close()


LAN = _lan()
MANIFEST = os.path.join(HERE, 'manifest.json')  # www 밖(id 목록이 공개되지 않게)
LOG = os.path.join(HERE, 'tap.log')  # 터치마다 단계별 시간(다 씀이 느릴 때 어디서 걸리는지)
MARGIN = 24  # 터치 오차(실측 2~5mm ≈ 20~45px). 사각형에서 이만큼 벗어나도 누른 것으로
TOUCHED = os.path.join(HERE, 'touched')  # 마지막 터치 시각(파일 mtime). 쓰는 중에는 sync가 지도로 돌리지 않게
BUSY = 90  # 초
# 타이머 소리 → 부저 세기(펌웨어 beep의 gain = PWM 켜진 비율. 0.5가 가장 크고 그 위는 더 커지지 않는다).
# 작게·보통이 귀에 안 맞으면 이 숫자만 바꾼다(다시 읽힐 것 없음). sound가 없는 옛 묶음은 크게.
GAIN = {'off': 0, 'low': 0.02, 'mid': 0.1, 'high': 0.5}
BACK = os.path.join(HERE, 'recipes_back')  # 마지막으로 누른 레시피 목록 화면 id(레시피의 ◀가 돌아갈 곳)


def token():
    if SETTINGS.get('token'):
        return SETTINGS['token']
    try:
        with open(os.path.join(HERE, 'token')) as f:
            return f.read().strip()
    except FileNotFoundError:
        if 'token' not in _entry:
            raise SystemExit('No token: add the Food Archiver integration (Settings → Devices & services), or put "token" in settings.json')
        return _entry['token']


_conn = None
T0 = time.time()
marks = {}


def api(path, body=None, raw=False):
    """한 번 연 HTTPS 연결을 계속 쓴다(Workers까지 왕복 약 320ms라 요청마다 TLS를 새로 열면 1초 넘게 더 듦)."""
    global _conn
    headers = {'Authorization': 'Bearer ' + token(), 'content-type': 'application/json', 'user-agent': 'food-archiver-ha', 'accept-encoding': 'gzip'}
    for retry in (False, True):
        _conn = _conn or http.client.HTTPSConnection(HOST, timeout=30)
        try:
            _conn.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body), headers)
            r = _conn.getresponse()
            data = r.read()
            if r.getheader('content-encoding') == 'gzip':
                data = gzip.decompress(data)
            marks['server'] = r.getheader('server-timing')
            break
        except (http.client.HTTPException, OSError):  # 서버가 놀던 연결을 닫았으면 한 번만 다시
            _conn.close()
            _conn = None
            if retry:
                raise
    if r.status >= 400:
        raise OSError(f'{path}: HTTP {r.status}')
    return data if raw else json.loads(data)


def write(path, data):
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def fetch(sid, m=None):
    path = f'{WWW}/{sid}.pb4'
    if not os.path.exists(path):
        entry = (m or load(MANIFEST, {})).get('screens', {}).get(sid, {})
        if entry.get('image'):  # 그림을 같이 쓰는 화면(옮길 칸 고르기): 그림을 받고 이 id로 하드 링크(패널 주소로 어떤 품목인지 구분)
            fetch(entry['image'], m)
            try:
                os.link(f"{WWW}/{entry['image']}.pb4", path)
            except FileExistsError:
                pass
        else:
            write(path, api(f'/panel/screens/{sid}.pb4', raw=True))
    return f'{LAN}/{sid}.pb4'


def prefetch(m):
    """m의 화면 중 아직 없는 것을 자식 프로세스가 받아 둔다. HA는 출력이 닫히면 바로 다음으로 가므로 자식은 출력을 닫는다."""
    if os.fork() == 0:
        global _conn
        try:
            os.close(1)
            os.close(2)
            _conn = None  # 부모와 TLS 연결을 나눠 쓰지 않게 새로
            for sid in m['screens']:
                fetch(sid, m)
        finally:
            os._exit(0)


def save_manifest(m, fetch_all=True):
    os.makedirs(WWW, exist_ok=True)
    if fetch_all:  # 화면 id는 내용 해시라 바뀐 화면만 새로 받는다
        for sid in m['screens']:
            fetch(sid, m)
    write(MANIFEST, json.dumps(m).encode())
    keep = set(m['screens'])
    for f in glob.glob(f'{WWW}/*.pb4'):
        if os.path.basename(f)[:-4] not in keep and time.time() - os.path.getmtime(f) > 3600:
            os.remove(f)


def refresh():
    """서버 manifest를 받는다. 바뀌었으면 지도만 받아 저장(나머지는 부른 쪽이 prefetch). (manifest, 바뀌었나)"""
    old = load(MANIFEST, {})
    m = api('/panel/manifest')
    if m['version'] == old.get('version'):
        for sid in m['screens']:  # 터치 때 manifest만 바꾸고 못 받은 화면을 채운다
            fetch(sid, m)
        return m, False
    fetch(m['map'], m)
    save_manifest(m, fetch_all=False)
    return m, True


def touched_recently():
    try:
        return time.time() - os.path.getmtime(TOUCHED) < BUSY
    except OSError:
        return False


def sync():
    # 지도만 받아 바로 띄우고 나머지 바뀐 화면은 뒤에서(HA에서 옮기기 → 패널까지 18초 → 몇 초). 그새 누른 화면이 아직 없으면 hit가 받는다.
    # 누가 패널을 쓰는 중(90초 안에 터치)이면 화면은 받아 두되 지도로 돌리지 않는다. 1분마다 도는 sync가 [조금 남음] 같은
    # 동작과 겹치면 결과 화면을 띄운 뒤 몇 초 만에 지도로 바뀌었음(H4 밤 확인).
    m, changed = refresh()
    if changed:
        if not touched_recently():
            print(f"{LAN}/{m['map']}.pb4", flush=True)
        prefetch(m)


def button(name, url):
    """본체 버튼. green: 서버 묶음을 다시 확인하고(안 되면 받아 둔 것) 지도. right/left: 지금 화면의 다음·이전 쪽(없으면 그대로).
    wake: 펌웨어가 절전 모드에서 와이파이를 켜고 붙음. green과 같되 지금 띄운 것이 이미 그 지도면 출력하지 않는다(30분마다 깜빡이지 않게)."""
    if name in ('green', 'wake'):
        try:
            m, changed = refresh()
        except OSError:
            m, changed = load(MANIFEST, None), False
        if m and (name == 'green' or os.path.basename(url).removesuffix('.pb4') != m['map']):
            print(f"{LAN}/{m['map']}.pb4", flush=True)
        if m:
            if changed:
                prefetch(m)
        return
    m = load(MANIFEST, None)
    screen = m and m['screens'].get(os.path.basename(url).removesuffix('.pb4'))
    target = screen and screen.get({'right': 'next', 'left': 'prev'}.get(name, ''))
    if target:
        print(fetch(target, m))


def hit(rects, x, y):
    best = None
    for r in rects:
        d = max(r['x'] - x, x - (r['x'] + r['w']), r['y'] - y, y - (r['y'] + r['h']), 0)
        if d <= MARGIN and (best is None or d < best[0]):
            best = (d, r)
    return best and best[1]


def mark(name):
    marks[name] = round(time.time() - T0, 3)


def find(url, x, y):
    """지금 화면과 누른 자리 → (manifest, 사각형). 시험 화면 등 묶음에 없는 화면이면 사각형 대신 'map'."""
    with open(TOUCHED, 'a'):
        os.utime(TOUCHED)
    m = load(MANIFEST, None)
    if m is None:
        return None, None
    sid = os.path.basename(url).removesuffix('.pb4')
    screen = m['screens'].get(sid)
    if screen and screen.get('kind') == 'recipes':
        write(BACK, sid.encode())
    return m, ('map' if screen is None else hit(screen['rects'], x, y))


def back_target(m, rect, came_from):
    """사각형이 갈 화면. back이면 들어온 목록(아직 묶음에 있을 때), 아니면 사각형의 show."""
    return came_from if rect.get('back') and came_from in m['screens'] else rect['show']


def came_from():
    try:
        with open(BACK) as f:
            return f.read().strip()
    except OSError:
        return None


def tap_hit(url, x, y):
    """집 안에서만: 'show 주소'(바로 띄울 화면) 또는 'post x y w h'(서버로 갈 버튼 자리, 먼저 반전해 보여 줌)."""
    m, rect = find(url, x, y)
    if rect is None:
        return
    if rect == 'map':
        print(f"show {LAN}/{m['map']}.pb4")
    elif 'show' in rect:
        try:
            print(f"show {fetch(back_target(m, rect, came_from()), m)}")
        except OSError:  # 그새 묶음이 바뀌어 없어진 화면
            print(f"show {LAN}/{m['map']}.pb4")
    else:
        print(f"post {rect['x']} {rect['y']} {rect['w']} {rect['h']}")


def tap_post(url, x, y):
    """서버 동작(다 씀, 옮기기). 결과로 띄울 화면 주소를 출력."""
    mark('start')
    m, rect = find(url, x, y)
    if not isinstance(rect, dict) or 'post' not in rect:
        return
    mark('action_sent')
    r = api('/panel/action', {'action': rect['post']})
    mark('action_done')
    if 'manifest' in r and r['manifest']['version'] != m['version']:
        save_manifest(r['manifest'], fetch_all=False)  # 띄울 화면만 바로 받고 나머지는 다음 sync에서
    new = r.get('manifest') or m
    if r.get('pb4'):  # 서버가 띄울 화면을 같이 보냄(왕복 한 번 아낌)
        write(f"{WWW}/{r['show']}.pb4", base64.b64decode(r['pb4']))
    print(fetch(r['show'], new), flush=True)
    for line in timer_lines(m, new, time.time()):
        print(line, flush=True)
    if 'sound' in m and new.get('sound') != m['sound']:  # 설정에서 타이머 소리를 바꿈: 그 크기로 한 번 들려 준다(끔이면 "beep 0")
        print(beep_line(new), flush=True)
    mark('printed')
    with open(LOG, 'a') as f:
        f.write(json.dumps({'at': time.strftime('%H:%M:%S'), 'action': rect['post'].split(':')[0], **marks}) + '\n')
    prefetch(new)  # 나머지 바뀐 화면(지도 등)은 뒤에서


def timer_lines(old, new, now):
    """묶음의 타이머가 달라진 것 → 자동화가 읽을 줄. 없어진 자리는 'timer 자리 0', 새로 생긴 것은 'timer 자리 남은 초'."""
    was = {t['slot']: t['ends'] for t in old.get('timers', [])}
    cur = {t['slot']: t['ends'] for t in new.get('timers', [])}
    return [f'timer {s} 0' for s in was if s not in cur] + [f'timer {s} {max(1, round(e / 1000 - now))}' for s, e in cur.items() if was.get(s) != e]


def beep_line(m):
    return f"beep {GAIN.get(m.get('sound'), GAIN['high'])}"


def rang(slot):
    """HA 타이머가 끝남: 부저 세기와 받아 둔 끝남 화면 주소를 출력하고, 서버에는 뒤에서 알린다(가족 폰 푸시, 그 단계 화면을 '끝났어요'로)."""
    global _conn
    m = load(MANIFEST, {})
    t = next((t for t in m.get('timers', []) if t['slot'] == slot), None)
    print(beep_line(m), flush=True)  # 묶음에서 타이머가 빠졌어도(취소한 타이머는 HA에서도 멈춰 여기 오지 않는다) 소리는 낸다
    if t is None:
        return
    with open(TOUCHED, 'a'):  # 1분마다 도는 sync가 끝남 화면을 지도로 바꾸지 않게(쓰는 중으로 침)
        os.utime(TOUCHED)
    print(fetch(t['done'], m), flush=True)
    if os.fork() == 0:
        try:
            os.close(1)
            os.close(2)
            _conn = None
            r = api('/panel/action', {'action': f'timerend:{slot}'})
            if r.get('manifest', m)['version'] != m['version']:
                save_manifest(r['manifest'])
        finally:
            os._exit(0)


def selftest():
    rects = [{'x': 0, 'y': 0, 'w': 100, 'h': 100, 'show': 'a'}, {'x': 200, 'y': 0, 'w': 100, 'h': 100, 'post': 'b'}]
    assert hit(rects, 50, 50)['show'] == 'a'
    assert hit(rects, 110, 50)['show'] == 'a'  # 오차 안
    assert hit(rects, 190, 50)['post'] == 'b'  # 더 가까운 쪽
    assert hit(rects, 150, 50) is None  # 둘 다에서 멂
    m = {'screens': {'list2': {}, 'all': {}}}
    assert back_target(m, {'show': 'all', 'back': True}, 'list2') == 'list2'  # 들어온 목록으로
    assert back_target(m, {'show': 'all', 'back': True}, 'gone') == 'all'  # 그 목록이 다시 그려져 없으면 서버가 정한 곳
    assert back_target(m, {'show': 'all', 'back': True}, None) == 'all'
    assert back_target(m, {'show': 'all'}, 'list2') == 'all'  # back이 아닌 사각형은 그대로
    t1, t2 = {'slot': 1, 'ends': 1_600_000}, {'slot': 2, 'ends': 1_090_400}
    assert timer_lines({}, {'timers': [t1]}, 1000) == ['timer 1 600']  # 새 타이머: 끝나는 때까지 남은 초
    assert timer_lines({'timers': [t1]}, {'timers': [t1, t2]}, 1000) == ['timer 2 90']  # 돌던 것은 건드리지 않음
    assert timer_lines({'timers': [t1, t2]}, {'timers': [dict(t1, rang=True)]}, 1000) == ['timer 2 0']  # 취소. 끝났다는 표시만 붙은 것은 그대로
    assert timer_lines({'timers': [t1]}, {'timers': [{'slot': 1, 'ends': 1_000_200}]}, 1000) == ['timer 1 1']  # 같은 자리를 다시 맞춤(이미 지난 때여도 1초)
    assert timer_lines({'timers': [t1]}, {}, 1000) == ['timer 1 0']
    assert beep_line({'sound': 'low'}) == 'beep 0.02' and beep_line({'sound': 'off'}) == 'beep 0'
    assert beep_line({}) == beep_line({'sound': 'high'}) == 'beep 0.5'  # 옛 묶음은 크게
    print('ok')


if __name__ == '__main__':
    if sys.argv[1:2] == ['selftest']:
        selftest()
    elif sys.argv[1:2] == ['sync']:
        sync()
    elif sys.argv[1:2] == ['map'] and os.path.exists(MANIFEST):  # 패널이 다시 켜졌을 때 띄울 지도
        print(f"{LAN}/{load(MANIFEST, {})['map']}.pb4")
    elif sys.argv[1:2] == ['rang'] and len(sys.argv) == 3 and sys.argv[2].isdigit():
        rang(int(sys.argv[2]))
    elif sys.argv[1:2] == ['battery'] and sys.argv[2:3] in (['low'], ['off']):
        print(api('/panel/action', {'action': f'battery:{sys.argv[2]}' + (f':{sys.argv[3]}' if sys.argv[3:] and sys.argv[3].isdigit() else '')}))
    elif sys.argv[1:2] in (['powerlost'], ['powerback']):  # 알릴지는 서버가 정한다(설정의 전원이 보조배터리·충전기일 때만). PCT가 숫자가 아니면(-1, 모름) 빼고 보냄
        print(api('/panel/action', {'action': sys.argv[1] + (f':{sys.argv[2]}' if sys.argv[2:] and sys.argv[2].isdigit() else '')}))
    elif sys.argv[1:2] == ['button'] and len(sys.argv) == 4:
        button(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] in (['hit'], ['post']) and len(sys.argv) == 5:
        (tap_hit if sys.argv[1] == 'hit' else tap_post)(sys.argv[2], int(float(sys.argv[3])), int(float(sys.argv[4])))
    else:
        sys.exit(__doc__)
