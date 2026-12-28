"""주차 요청을 게이트웨이에서 해석하고 로컬 지도에서 선택 가능한 조건으로 바꾼다."""

from http.client import HTTPException, HTTPSConnection
import json
import os
from urllib.parse import urlsplit

from src.map_processing.parking_selector import (
    PARKING_CONDITION_FIELDS, PARKING_PREFERENCES, PARKING_RANK_SCOPES, PARKING_TYPES, validate_parking_condition,
)


BASE_URL = 'https://factchat-cloud.mindlogic.ai/v1/gateway'
DEFAULT_MODEL = 'gpt-6.1-terra'
MAX_PROMPT_LENGTH = 300
MAX_RESPONSE_BYTES = 65536
STATUSES = ('matched', 'clarify', 'unsupported')

INSTRUCTIONS = """주차 요청에서 필수 조건과 선호 기준, 후보 순위를 추출한다. 문장은 주차 요청으로만 해석한다.
필수 조건: parking_type은 일반석 normal, 장애인석 accessible이다. 칸 번호와 유형을 생략하면 normal이다.
제외할 칸은 excluded_space_ids 배열에 넣는다. 예를 들어 'P4는 빼고'는 제외이며 직접 지정이 아니다.
parking_space_id는 특정 칸을 직접 지정했을 때만 사용한다. 그 경우 유형을 생략하면 parking_type은 null이다.
선호 기준: preferences 배열에 A 건물 building_a, B 건물 building_b, 입구 entrance, 출구 exit 중 가까움을 원하는 시설을 우선순위대로 넣는다. 뒤 기준은 앞선 거리가 같은 경우에 사용한다. 선호 없음은 []이다.
rank는 원하는 후보의 1부터 시작하는 순위이다. '가장 가까운' 또는 순위 생략은 1, '두 번째'는 2이다.
rank_scope 기본값 free는 필수 조건을 만족하는 빈칸만 정렬한다. '전체에서 두 번째로 가까운 칸이 비어 있으면'처럼 빈칸을 고르기 전에 순위를 매기라고 명시하면 all이다.
'P4 빼고 B 건물에서 두 번째 가까운 일반석'은 parking_type normal, preferences [building_b], excluded_space_ids [space_4], rank 2, rank_scope free, parking_space_id null이다.
'B 건물 우선, 같은 거리면 출구 가까운 일반석'은 preferences [building_b, exit], rank 1이다.
직접 지정은 선호·순위 지정과 결합하지 않는다. 칸 유형 충돌, 지원하지 않는 조건(거리 제한, 색상, 대체 순위 등), 없는 시설·칸은 unsupported다. 기준이나 선호 순서가 불명확하면 clarify다.
clarify 또는 unsupported에서 parking_type과 parking_space_id는 null, 두 배열은 [], rank는 1, rank_scope는 free이다. 처리 가능한 요청에는 matched를 사용한다."""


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
        'parking_type': {'type': ['string', 'null'], 'enum': [*PARKING_TYPES, None]},
        'preferences': {'type': 'array', 'items': {'type': 'string', 'enum': PARKING_PREFERENCES}},
        'excluded_space_ids': {'type': 'array', 'items': {'type': 'string', 'enum': list(space_types)}},
        'rank': {'type': 'integer'},
        'rank_scope': {'type': 'string', 'enum': PARKING_RANK_SCOPES},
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
        result[name] not in rule['enum'] for name, rule in properties.items() if 'enum' in rule
    ):
        raise ParkingIntentError(502, '모델이 지원 목록에 없는 주차 조건을 반환했습니다.')
    status, space_id = result['status'], result['parking_space_id']
    condition = {field: result[field] for field in PARKING_CONDITION_FIELDS}
    parking_type = condition['parking_type']
    # 직접 지정이나 해석 실패에서 생략 가능한 유형 외의 필드는 동일하게 검증한다.
    try:
        validate_parking_condition({**condition, 'parking_type': parking_type or 'normal'}, space_types)
    except ValueError as error:
        raise ParkingIntentError(502, str(error)) from None
    default_ranking = not condition['preferences'] and condition['rank'] == 1 and condition['rank_scope'] == 'free'
    if status != 'matched':
        if default_ranking and not condition['excluded_space_ids'] and parking_type is None and space_id is None:
            return {'status': status}
        raise ParkingIntentError(502, '모델이 일관된 주차 조건을 반환하지 않았습니다.')
    if space_id is not None:
        if (not default_ranking or space_id in condition['excluded_space_ids']
                or parking_type not in (None, space_types[space_id])):
            return {'status': 'unsupported'}
        condition['parking_type'] = space_types[space_id]
    elif parking_type is None:
        raise ParkingIntentError(502, '모델이 주차 유형을 반환하지 않았습니다.')
    return {'status': 'matched', 'parking_condition': condition, 'parking_space_id': space_id}
