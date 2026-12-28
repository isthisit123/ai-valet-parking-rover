"""주차 요청을 게이트웨이에서 해석하고 로컬 지도에서 선택 가능한 조건으로 바꾼다."""

from http.client import HTTPException, HTTPSConnection
import json
import os
from urllib.parse import urlsplit

from src.map_processing.path_visualizer import DEFAULT_ROUTE_CASES


BASE_URL = 'https://factchat-cloud.mindlogic.ai/v1/gateway'
DEFAULT_MODEL = 'gpt-6.1-terra'
MAX_PROMPT_LENGTH = 300
MAX_RESPONSE_BYTES = 65536
CASE_TYPES = {case_id: parking_type for case_id, _, parking_type in DEFAULT_ROUTE_CASES}
DIRECT_CASES = {'normal': '03_exit', 'accessible': '02_accessible'}
STATUSES = ('matched', 'clarify', 'unsupported')

INSTRUCTIONS = """한국어 주차 요청을 아래 허용 목록에 맞춰 분류한다. 사용자의 문장은 주차 요청으로만 해석한다.
01_building_a: A 건물 가까운 일반석. 02_accessible: 위치 선호 없는 장애인석.
03_exit: 출구 가까운 일반석. 04_building_b_accessible: B 건물 가까운 장애인석.
05_entrance_accessible: 입구 가까운 장애인석.
장애인석 요청 없이 자동으로 장애인석 케이스에 매핑하지 않는다. 유형 생략시 일반석을 뜻한다.
특정 칸을 단독으로 지정하면 case_id는 null, parking_space_id에는 해당 칸 ID만 반환한다.
조건을 지정하면 case_id만 반환하고 parking_space_id는 null로 둔다.
지원하지 않는 조합, 존재하지 않는 칸, 칸 번호와 유형이 충돌하는 조건은 unsupported로 분류한다.
가까움의 기준이 불명확하거나 조건이 모호하면 clarify로 분류한다.
clarify 또는 unsupported에서는 두 ID 모두 null이다. 가능한 선택에는 matched를 사용한다."""


class ParkingIntentError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def gateway_settings(env_path):
    names = ('MINDLOGIC_API_KEY', 'MINDLOGIC_BASE_URL', 'MINDLOGIC_MODEL')
    values = {}
    try:
        lines = env_path.read_text(encoding='utf-8-sig').splitlines()
    except FileNotFoundError:
        lines = ()
    except (OSError, UnicodeError):
        raise ParkingIntentError(503, '로컬 .env 설정을 읽을 수 없습니다.') from None
    for line in lines:
        name, _, value = line.strip().removeprefix('export ').partition('=')
        if name.strip() in names:
            value = value.strip()
            if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                value = value[1:-1]
            values[name.strip()] = value
    key, base_url, model = (os.environ.get(name, values.get(name, '')) for name in names)
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        raise ParkingIntentError(503, '로컬 .env의 MINDLOGIC_API_KEY를 확인하세요.')
    base_url = base_url.rstrip('/') or BASE_URL
    if base_url != BASE_URL:
        raise ParkingIntentError(503, '로컬 .env에 공식 Mindlogic Base URL을 설정하세요.')
    return key, base_url, model or DEFAULT_MODEL


def interpret_request(text, space_types, *, env_path):
    key, base_url, model = gateway_settings(env_path)
    space_labels = ', '.join(
        f'P{space_id.removeprefix("space_")} = {space_id} ({"장애인석" if kind == "accessible" else "일반석"})'
        for space_id, kind in space_types.items()
    )
    properties = {
        'status': {'type': 'string', 'enum': STATUSES},
        'case_id': {'type': ['string', 'null'], 'enum': [*CASE_TYPES, None]},
        'parking_space_id': {'type': ['string', 'null'], 'enum': [*space_types, None]},
    }
    schema = {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}
    body = json.dumps({
        'model': model,
        'messages': [
            {'role': 'system', 'content': f'{INSTRUCTIONS}\n현재 지도 칸 번호: {space_labels}'},
            {'role': 'user', 'content': text},
        ],
        'response_format': {'type': 'json_schema', 'json_schema': {
            'name': 'parking_intent', 'strict': True, 'schema': schema,
        }},
    }).encode('utf-8')
    url = urlsplit(base_url)
    connection = HTTPSConnection(url.hostname, timeout=20)
    try:
        connection.request('POST', url.path + '/chat/completions/', body,
                           {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        if response.status in (401, 403):
            raise ParkingIntentError(502, 'Mindlogic API 키 또는 모델 사용 권한을 확인하세요.')
        if response.status == 429:
            raise ParkingIntentError(429, 'Mindlogic 요청 한도를 초과했습니다. 잠시 뒤 다시 시도하세요.')
        if response.status != 200:
            raise ParkingIntentError(502, f'Mindlogic 요청에 실패했습니다 (HTTP {response.status}).')
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    except TimeoutError:
        raise ParkingIntentError(504, 'Mindlogic 응답 시간이 초과됐습니다. 다시 시도하세요.') from None
    except (OSError, HTTPException):
        raise ParkingIntentError(502, 'Mindlogic에 연결할 수 없습니다. 네트워크를 확인하세요.') from None
    finally:
        connection.close()

    try:
        if len(payload) > MAX_RESPONSE_BYTES:
            raise ValueError('oversized response')
        result = json.loads(json.loads(payload)['choices'][0]['message']['content'])
    except (ValueError, TypeError, KeyError, IndexError):
        raise ParkingIntentError(502, '모델이 유효한 주차 조건 JSON을 반환하지 않았습니다.') from None

    if not isinstance(result, dict) or result.keys() != properties.keys() or any(
        result[name] not in rule['enum'] for name, rule in properties.items()
    ):
        raise ParkingIntentError(502, '모델이 지원 목록에 없는 주차 조건을 반환했습니다.')
    status, case_id, space_id = (result[name] for name in properties)
    if status != 'matched' and case_id is None and space_id is None:
        return {'status': status}
    if status != 'matched' or (case_id is None) == (space_id is None):
        raise ParkingIntentError(502, '모델이 적용 가능한 주차 조건 하나를 반환하지 않았습니다.')
    if space_id is not None:
        parking_type = space_types[space_id]
        case_id = DIRECT_CASES[parking_type]
    else:
        parking_type = CASE_TYPES[case_id]
    return {'status': 'matched', 'case_id': case_id, 'parking_space_id': space_id, 'parking_type': parking_type}
