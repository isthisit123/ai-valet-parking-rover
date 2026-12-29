# Q-ROVER 팀 통합 가이드

2026-11-25 최종 버전 기준입니다. 설치·실행은 [README](../README.md), 확인한 결과와 남은 한계는 [로드맵](ROADMAP.md)을 참고합니다. 아래의 JSON 예시는 필수 형식을 설명하는 발췌이며 전체 응답 스키마를 대체하지 않습니다. 실제 필드 검증은 생산·소비 코드와 테스트를 기준으로 합니다.

## 최종 웹 주행의 연결 구조

| 구간 | 생산자 → 소비자 | 형식과 역할 |
| --- | --- | --- |
| 영상·인식 | Python 웹 서버 → 웹/API | 같은 카메라 프레임으로 ArUco·차량·점유를 갱신합니다. 기본 서버 포트는 8001입니다. |
| 웹 선택 | 웹 테스트 → `web_drive.py` | `/api/rover-pose`의 `arrival_test`와 `/api/parking-occupancy`에서 현재 목적지·상태를 읽습니다. |
| 좌표·계획 | 같은 캡처의 보정 → PC 주행기 | 높이 보정한 마커 중심과 도로 그래프를 world cm로 변환합니다. 첫 점은 새 관측의 실제 위치, 마지막 점은 현재 `parking_space_id`의 중심입니다. |
| 모터 명령 | PC → App Lab Python → MCU | TCP 8765의 줄 단위 JSON을 Bridge의 `encoder_step/poll/stop` 호출로 전달합니다. |

최종 앱 파일은 `apps/qrover_encoder/q_rover_encoder_receiver.zip`입니다. MCU는 엔코더 방식이므로 PC에는 `--encoder-drive`를 지정합니다. 기본 웹 주행에 별도 UDP 위치 전송기는 필요하지 않습니다. `apps/q_rover_receiver/`의 속도 명령 방식은 별도 호환 구현입니다.

| API | 용도 | 최종 주행기의 사용 |
| --- | --- | --- |
| `GET /api/rover-pose` | 원본 ArUco 관측과 `arrival_test` 상태 | 현재 촬영 시각·마커·테스트·목적지 확인 |
| `GET /api/parking-occupancy` | 현재 지도·캡처의 점유와 TTL | 목적지의 최신 `free` 상태 검사 |
| `POST /api/parking-intent` | 자연어 해석과 현재 지도 기준 선택값 확인 | 웹 UI가 먼저 호출하고 적용한 조건을 기존 시작 API에 전달 |
| `POST /api/arrival-test/start`, `/api/arrival-test/stop` | 웹 테스트 시작·중단 | 웹 UI가 호출하며 주행기는 상태 변화를 읽음 |
| `POST /api/camera/start`, `/api/camera/monitor`, `/api/camera/stop` | Python 카메라·감시 제어 | 웹 UI의 카메라·감시 모드 |
| `POST /api/camera/map-capture` | Python 카메라 원본에서 지도 생성 | 웹 UI의 PNG 전송·맵 생성 |
| `POST /api/map-capture` | 브라우저·파일 원본 PNG의 지도 생성 | 별도 입력 경로 |

`POST /api/parking-intent`는 `text`와 현재 `capture_id`를 받습니다. 해석 성공 시 `status: matched`, `capture_id`, `parking_condition`, `parking_space_id`, `preview`를 반환합니다. “P4를 빼고 B 건물에서 두 번째로 가까운 일반석”의 조건은 `{ "parking_type": "normal", "excluded_space_ids": ["space_4"], "preferences": ["building_b"], "rank": 2, "rank_scope": "free" }`입니다. `preferences`는 우선순위 배열이고, `rank_scope: all`은 유형과 제외 조건을 적용한 전체 칸에서 순위를 정한 뒤 점유를 확인합니다. 자동 선택에서는 `parking_space_id`가 `null`이고 현재 후보는 `preview.parking_space_id`에 들어갑니다. `clarify`와 `unsupported`는 화면에서 안내합니다.

웹은 `GET /api/arrival-tests`에 `capture_id`와 JSON 문자열 `parking_condition`을 보내 후보를 갱신합니다. `parking_space_id`는 직접 지정, `confirmed_space_id`는 사용자가 적용한 후보입니다. 자연어 조건으로 시작할 때 `POST /api/arrival-test/start`에 `parking_condition`과 `expected_parking_space_id`를 보내고, 최신 상태에서 확인한 후보의 빈칸을 검증합니다. 주행 중 자동 변경을 켠 자연어 조건은 현재 목표가 점유된 경우에만 저장한 조건과 순위를 다시 적용합니다. 목표가 미확인 상태이면 경로 안내를 차단합니다. 수동 프리셋은 기존 `case_id`로 시작하며, 주행기는 실행 중 상태의 `parking_space_id`를 읽습니다. 기존 단일 `preference`와 `parking_type` 형식도 받을 수 있습니다.

웹 주행기는 같은 PC의 localhost HTTP 서버만 허용합니다. 보드의 핫스팟 IP는 이 웹 API 주소가 아니라 TCP 모터 수신 앱의 주소입니다.

## 최종 엔코더 명령과 응답

각 요청은 증가하는 정수 `seq`와 `type`을 갖고 줄바꿈으로 끝납니다. `mode`는 1 전진·2 시계 회전·3 반시계 회전이며 `pulses`는 각 바퀴의 상승 에지 목표 수입니다. 수신기는 전진 최대 8·회전 최대 2펄스를 허용하고, 현재 웹 주행기는 전진 1~5·회전 1~2펄스를 요청합니다.

```jsonl
{"seq":1,"type":"stop"}
{"seq":1,"state":0}
{"seq":2,"type":"step","mode":1,"pulses":5}
{"seq":2,"state":1}
{"seq":3,"type":"poll"}
{"seq":3,"state":0}
```

위 예시는 요청·응답이 번갈아 나오는 한 연결의 예입니다. `state=0`은 정지/완료, `1`은 구동 중, `2`는 ToF 장애물 대기, `3`은 ToF 측정 대기, 음수는 저장된 MCU 고장입니다. `2` 또는 `3`을 받은 웹 주행기는 연결을 유지하고 `poll`로 해제를 기다립니다. `stop`은 대기 중에도 제동을 유지하고 `0`을 반환합니다. Bridge 호출 실패 시 Python은 가능한 경우 같은 `seq`의 `error`를 보내고 연결을 끝냅니다. MCU 고장은 자동 해제하지 않습니다. 최종 Python의 시작 문구에는 `step / timed_step`이 있지만 최종 MCU는 `timed_step` RPC를 제공하지 않습니다.

| 항목 | 최종 설정 |
| --- | --- |
| PC TCP 연결 / 주행·조회 응답 / `stop` 응답 대기 | 2초 / 1.5초 / 2.5초 |
| App Lab 클라이언트 대기 / Bridge RPC 대기 | 5초 / 2초 |
| MCU heartbeat / 엔코더 정체 / 작업 제한 | 2초 / 1.5초 / 6초 |
| MCU 제동 후 새 작업 대기 | 200ms |
| 위치 / 점유 유효 시간 | 촬영 후 200ms / 최대 5초 |
| 도착 | 새 관측 한 장에서 마커 중심과 목표 중심 거리 ≤ 기본 2cm |

PC는 `stop`을 즉시 보내고 Bridge가 최대 2초를 기다린 뒤 반환한 정지 확인 또는 오류를 수신합니다. `step`과 `poll`은 1.5초에 응답이 없으면 연결을 닫습니다. 오류가 발생하면 PC와 App Lab 로그를 같은 시각으로 대조합니다.

마커가 일시적으로 안 보이면 제동하고 같은 테스트에서 새 관측을 기다립니다. 웹 위치·점유 HTTP 응답이 끊기면 기존 위치를 폐기하고 제동한 채 첫 통신 실패부터 1초 안에 재시도합니다. 같은 테스트의 제동 이후 촬영한 새 위치와 유효한 점유를 확인한 뒤 재개합니다. 새 테스트·지도/보정 변경·웹 Stop·목적지 점유 또는 만료·MCU 고장·보드 통신 실패·웹 복구 기한 초과는 종료 사유입니다. `q_rover_encoder_receiver_tof_resume.zip`은 12cm 이하나 ToF 거리 무효·만료에서 제동하고, 15cm 이상인 유효 관측 3회와 새 ArUco 관측을 확인해 재개합니다. 기본 ZIP의 ToF는 비활성화되어 있습니다.

## 통합 기준 지도·점유·경로

| 항목 | 기준 |
| --- | --- |
| 기본 지도 | `parking_map_real`. OCR 원본과 같은 해상도의 종이 바깥 처리 PNG 및 대응 라벨을 사용합니다. |
| ID | A/B → `building_a`/`building_b`, EN/EX → `entrance`/`exit`, P1~P6 → `space_1`~`space_6`. P3·P6은 장애인석입니다. |
| 지도 일치 | `map_id`, `id_assignment_revision`, `map_image_sha256`을 비교합니다. 현재 ID 버전은 `ocr-p-labels-v1`입니다. SHA-256은 **기준 지도 PNG**의 값입니다. |
| 좌표 | 지도와 카메라 픽셀은 각각의 프레임에서 사용합니다. 주행의 원점은 전지 왼쪽 위, 단위는 cm, +x는 오른쪽, +y는 아래입니다. 각도는 오른쪽 0°, 시계 방향이 양수입니다. |
| 점유 | 실제 관측 시각 기준 기본 TTL 5초, `free` 신뢰도 0.5 이상인 칸만 선택합니다. 오래되거나 누락된 칸은 `unknown`입니다. |

같은 물리적 칸의 ID는 유지하고, 인쇄 번호를 다시 붙여 ID를 바꾸면 버전을 올립니다. 내부 도로 노드 번호 `N…`는 다시 생성될 수 있습니다. 기본 지도의 사진이나 ID 버전이 바뀌면 의미 지도·ROI·보정·경로를 함께 확인하세요.

## 담당과 전달물

웹 소스와 차량 모델은 저장소의 `web/parkinghaeven/`을 기본으로 사용합니다. `models/parking_cars.onnx`는 단일 car 클래스 모델이며 실제 파일을 Git에 포함합니다. COCO 80클래스 `yolov8n.onnx`로 대체하지 않습니다. 모델 해시·출력 `[1,5,8400]` 규약은 `web/parkinghaeven/models/manifest.json`에 있습니다. 모델이 없으면 HTTP 서버 시작 시 명확히 실패하며, 외부 웹 폴더만 모델이 없는 경우에는 포함된 모델을 제공합니다.

| 담당 영역 | 유지·인계 책임 | 전달물 |
| --- | --- | --- |
| 지도·경로 | 지도 ID·시설 매핑·연결 그래프·캡처별 보정을 유지합니다. | 원본 PNG·라벨·graph/semantic·보정 보고서 |
| 점유 인식 | 같은 카메라·영역의 최신 점유와 미관측 처리를 유지합니다. | `free/occupied/unknown`과 관측 시각·지도 식별자 |
| 로버 제어 | 최종 앱·PC 명령 호환성과 실물 배선·극성·정지 동작을 인계합니다. | Import ZIP·동일 소스·실측 환경·정지 및 도착 기록 |

## 카메라 점유 설정

내장 웹의 기본 웹캠은 Python 서버가 소유합니다. 감시 시작 시 현재 캔버스에서 확정한 여섯 영역을 같은 카메라 세션·캡처의 원본 픽셀로 변환합니다. Python은 촬영 시각·세션·프레임 번호를 유지한 채 기존 ArUco·도착·점유 소비자에 직접 전달합니다. HTTP GET 계약은 동일하며 Python 모드에서 브라우저의 웹캠 관측 POST는 거부합니다. 아래의 JPEG 업로드와 차량 Worker는 `--browser-camera` 경로에 해당합니다. [실행·최소화 검증](RUN_GUIDE.md#python-웹캠으로-백그라운드-감시)

### HTTP 지도에서 웹 구역 자동 등록

지도 생성 패널의 렌즈 X·Y·Z와 마커 높이는 PNG 요청의 선택 헤더 `X-Rover-Camera-Position`으로 전달합니다. 값은 `{"camera_position_cm":[53,151.7,111.5],"marker_height_cm":12}` 형식입니다. 높이 필드 생략 시 12cm가 적용됩니다. 전체 헤더 생략 시 기존 지도 API 동작을 유지합니다. 유한 숫자 3개, 0 이상 마커 높이, Z>마커 높이를 검사하고 현재 웹캠 세션·유효한 원본 크기 및 서버 `--marker-layout`이 있어야 등록할 수 있습니다.

cm 검증과 지도·경로 게시가 모두 성공하면 응답 `camera_position.status: saved` 및 `files.camera_position`을 추가하고 `world/camera_position.json`을 같은 폴더 교체 작업으로 게시합니다. 최종 캡처 보고서·보정 파일 해시에 묶으므로 기존 위치 전송기가 그대로 읽습니다. 검증 실패 시 `camera_position.status: not_saved`와 이유를 표시하고 설정을 생성하지 않습니다. 기존 ParkingHaeven 원본·YOLO 모델·픽셀 좌표 API는 변경하지 않습니다.

결과 게시의 Windows 디렉터리 잠금(5/32/33)은 최대 6회 재시도합니다. 지속 실패 시 이전 지도를 복원하며, 복원까지 실패하면 임시 빌드 폴더 외부의 `.previous-<고유값>`에 이전 결과를 보존하고 위치를 오류로 알립니다. 새 지도 게시 뒤 백업 정리만 실패한 경우 응답의 선택 필드 `cleanup_warning`과 서버 로그로 알립니다. 복원 실패 백업을 실행 산출물 정리 대상으로 자동 삭제하지 않습니다.

실물 지도에서 OCR 힌트 수와 색상 주차칸 수가 다르면 공통 의미 지도 생성 단계가 같은 PNG의 어두운 영상 기준으로 주차칸만 한 번 재검출합니다. 기존 OCR 결과·ID·장애인석 유형·검은 시설 검출은 유지하고, 각 힌트가 동일 유형 영역 하나에 유일하게 매칭되는지 검사합니다. 성공한 의미 지도에는 선택 필드 `parking_detection_profile: low_light_retry`를 추가합니다. 실패 시 6개를 임의로 채우지 않으며 기존 게시 지도를 보존합니다.

기본 OCR 지도 생성은 `semantic.json`의 주차칸에 `polygon_px: [[x,y], ...]`를 추가합니다. 기존 `bbox`, `center`, `area`, 시설·칸 ID와 도로 연결 계약은 유지합니다. 글자 내부 구멍을 제외한 색상 영역의 볼록 외곽을 단순화하며, 네 점 근사가 외곽 면적의 93% 이상을 보존할 때 사각형을 사용합니다. 그 외에는 외곽의 추가 꼭짓점을 유지합니다. cm 지도에서는 같은 점을 변환한 `polygon_cm`을 사용하고 `polygon_px`를 섞지 않습니다.

`POST /api/map-capture`의 추가 응답 `parking_regions`와 고정 `parking_regions.json`은 `schema_version: "1.0"`, `capture_id`, 지도 식별자 3개, `source_sha256`, `camera_source`, `image_size_px`, `coordinate_frame: "capture_image"`, `unit: "pixel"`, 왼쪽 위 원점·오른쪽/아래 축, `regions`를 포함합니다. 구역은 `{id:"P1", parking_space_id:"space_1", type:"normal", points:[{x,y},...], occupied:null, occupancy_status:"unknown"}` 형식입니다. 외곽 내보내기 실패는 `parking_regions.status: "failed"`로 구분하고 지도·경로 결과는 보존합니다. 구버전 JSON 소비자는 새 필드를 무시할 수 있습니다.

수신 웹은 정상 게시된 동일 응답 안의 여섯 칸과 식별자를 검증한 뒤 현재 캔버스 픽셀로 크기를 맞춥니다. `PARKING_SYSTEM_CONFIG`의 현재 소스 키에만 저장하며 다른 소스 설정은 유지합니다. 촬영 시점과 적용 시점의 소스·카메라 세션·원본 크기·종횡비가 달라지면 적용을 중단합니다. 웹 설정에는 지도 식별자와 `image_size_px`, `coordinate_frame: "parking_heaven_canvas"`를 함께 저장합니다. 고정 URL의 과거 결과를 다시 읽어 자동 적용하지 않습니다. 이후 창 크기나 카메라 구도가 바뀌면 다시 맵을 생성하고 외곽을 확인하세요.

자동 등록은 구역 설정만 완료합니다. 웹은 설정 모드로 전환하고 빈칸 통계는 미확인으로 표시합니다. 저장된 boolean·좌표 내보내기만으로 최신 빈칸을 보장하지 않습니다. 상단 **모드 선택 → 감시 모드**에서 차량 검출을 시작하면 아래 실시간 브리지가 관측 시각·지도 식별자·카메라 세션을 붙여 픽셀 도착 테스트에 전달합니다. 점유 모듈의 `free/occupied/unknown` 규약은 유지합니다.

### 웹 점유와 픽셀 도착 테스트의 실시간 연결

`scripts/parking_occupancy_bridge.js`는 기존 `YOLODetector.detect/postprocess/checkParkingOccupancy` 결과를 재사용합니다. 성공한 postprocess와 오류 반환 `[]`를 구별하고, 모델 오류·다른 구역/소스·캔버스 크기 변경은 빈칸으로 보내지 않습니다. 브라우저의 한 추론을 추가로 실행하지 않습니다. 동일 상태라도 새 추론 결과가 나올 때마다 전송하고 전송 중 중첩은 방지합니다. 전송이 2초 안에 끝나지 않으면 요청을 해제해 다음 새 관측을 보낼 수 있게 합니다. 과거 관측으로 heartbeat를 만들지 않습니다. 감시 중단·통신 유실 시 서버는 TTL로 무효화합니다.

`aruco-result`의 원본 카메라 픽셀 관측을 최대 64개·5초 동안 보관하고, YOLO 입력의 **촬영 시각**에서 가장 가까운 ±150ms 관측과 비교합니다. 추론 완료 후의 최신 위치를 그대로 쓰지 않습니다. 관측 당시 유효한 `detected`·설정된 로버 ID·동일 카메라 세션/종류/원본 크기를 요구하고, 네 모서리를 YOLO 캔버스로 비율 변환합니다. 마커 전체를 포함하고 마커 면적의 30배 이하이며 마커 중심이 박스 내부 10~90%에 있는 후보가 정확히 하나일 때만 그 검출을 로버로 제외합니다. 더 가까운 lost/stale 관측·ID 불일치·부분 겹침·큰 박스·복수 후보에는 제외하지 않습니다. 남은 모든 차량 검출로 기존 점유 계산을 다시 수행해 같은 칸의 다른 차량은 보존합니다. 화면 표시도 같은 필터 결과를 사용합니다.

스냅샷의 `occupancy_scope: other_vehicles_excluding_controlled_rover`는 제어 중인 로버를 제외한 다른 차량 기준임을 명시합니다. `rover_exclusion`은 적용 상태·제외 수·마커 ID/프레임/촬영 시각·시각 차이·캔버스 좌표·제외 박스를 기록하고 GET 점유 상태에도 전달합니다. 일반 차량 전체의 공용 빈칸 정보와 이 로버의 계획용 후보 정보를 스코프로 구분합니다. 모델·카메라·추론을 추가로 실행하지 않습니다.

일시적인 lost 프레임은 양쪽 ±150ms에 실제로 읽은 동일 로버 ID가 있고, 두 관측의 모서리가 같은 유일한 차량 박스 안에 있으며 이동량이 마커 한 변의 약 절반 이내일 때만 본체 분류를 유지합니다. `association_method: bracketed_marker_observations`와 지원 프레임 ID로 구분합니다. 한쪽 관측뿐이거나 ID 중복·빠른 이동·박스 모호함에는 적용하지 않습니다. 이 처리는 차량 역할의 연결에만 사용하며 누락 프레임의 ArUco 현재 좌표나 도착 관측을 생성하지 않습니다.

차량 검출의 최솟값은 **0.70(포함)**입니다. 서버는 `/js/YOLODetector.js`에 인터페이스가 같은 Worker 프록시를 제공하고, `/rover-original-yolo.js`로 기존 소스의 전후처리를 재사용합니다. 모델 추론은 `/parking-detection-worker.js` 안에서 한 번씩 수행하며 WASM 스레드는 하나를 사용합니다. 입력/출력 Tensor를 작업 종료 때 정리하고 모델 오류·누락 출력을 성공한 빈 프레임으로 반환하지 않습니다. 웹의 500ms 반복 호출도 이전 표시·추론이 끝나기 전이면 건너뜁니다. 원본 ParkingHaeven 소스를 덮어쓰거나 메인 스레드 추론으로 자동 대체하지 않습니다. 브라우저가 Worker를 로드하지 못하면 초기화 오류를 해결한 뒤 다시 시험해야 합니다.

`POST /api/parking-occupancy`는 기존 `schema_version: "0.1-draft"` 점유 규약에 필수 `capture_id`, `camera_source`를 추가합니다. 지도 식별자 3개와 관측 시각도 필수입니다. `spaces`의 상태는 `free/occupied/unknown`이며 누락은 unknown입니다. 웹 boolean을 명시적 상태로 변환할 때 `confidence: 0.5`를 소비 기준값으로 사용하며 측정된 모델 정확도/차량 검출 확률을 뜻하지 않습니다. 서버는 과거·미래·역순·중복 관측과 다른 지도/세션을 거부합니다. 최신 스냅샷은 `data/rover_runs/occupancy/latest.json`에 원자적으로 갱신합니다. GET은 원시 상태 `raw_states`와 연속 확인된 `states`, `observed_at`, TTL·나이·fresh를 반환합니다.

픽셀 테스트도 공통 기본 **5초 TTL**을 적용합니다. 촬영 시각으로부터 만료시키며 수신/조회 시각으로 오래된 프레임의 수명을 늘리지 않습니다. free는 최소 3개의 새 관측이 촬영 시각 기준 2초 이상에 걸쳐 판정돼야 후보로 인정하고 occupied/unknown은 즉시 반영합니다. 연속성 검사는 `(이번 촬영 시각 - 이전 촬영 시각)`으로 수행해 추론 시간을 공백에 더하지 않습니다. 새 관측 없이 대기한 시간은 확인 기간에 포함하지 않습니다. 실제 관측 공백이 TTL을 넘으면 free 확인을 다시 시작합니다. ArUco 위치 만료는 별도 200ms를 유지합니다. 저장 파일 소비자도 관측 시각·TTL·현재 지도 식별자를 확인해야 합니다.

웹 조건/칸 목록은 고유 ID 목록이 바뀔 때만 항목을 생성합니다. 같은 ID에 대한 상태 변화에서는 기존 option·선택값을 유지하며 조건 이름은 목표와 분리해 고정 표시합니다. 칸 목록에 포커스가 있으면 표시 글자 갱신은 blur까지 보류하되, 최신 서버 상태에 따른 시작 차단은 계속 적용합니다. 점유 연결 표시는 서버 상태를 기준으로 통일하고 관측 나이·만료 시간을 함께 표시합니다.

`ArrivalTest`는 HTTP 서버에서 항상 `LiveParking`을 연결합니다. 조건별 후보는 기존 `parking_selector`의 순위와 유형 제한을 유지하며 최신 free만 넘깁니다. 시작 요청의 `parking_space_id`(생략/null이면 자동)와 `auto_retarget`(기본 true)이 추가됐습니다. 직접 지정한 occupied는 거부하고 안내하지 않습니다. 초기 경로는 유효한 ArUco 관측 후 현재 위치를 가장 가까운 도로 간선 픽셀에 투영해 시작합니다. 그 간선을 두 조각으로 나누고 평행 간선·방향·도로 마스크를 검증한 경로를 사용합니다. 카메라 실측값이 등록된 경우 높이 보정한 바닥 기준 위치를 사용하며, 미등록 시 상단 마커의 영상 좌표임을 표시합니다.

도착 목표는 **칸 중앙**입니다. `arrival_geometry.arrival_circle`이 `polygon_px`의 면적과 기하 중심을 사용하고, 구버전 지도에 외곽이 없으면 bbox를 사용합니다. 요청 `arrival_area_ratio`는 기본 0.5, 허용 0.1~0.75입니다. `sqrt(칸 면적 × 비율 / π)`로 반지름을 구하고, 중심부터 가장 가까운 변까지 거리로 제한해 원 전체를 칸 안에 둡니다. `arrival_region`은 `center_px`, `radius_px`, `parking_area_px2`, `requested_area_ratio`, `actual_area_ratio`, `max_radius_px`, `geometry_source`를 포함합니다. 화면과 서버가 같은 중심·반지름을 사용하며, 원 안에서 처음 관측한 위치와 최소 2초 뒤 새 유효 위치가 안정 반경 이내로 일치하면 판정합니다. 중간 이동·원 이탈 관측은 기준점을 초기화합니다. 목적지 변경 시 새 칸의 중심·반지름·도착 유지 시간을 함께 갱신합니다. HTTP 실시간 모드에서는 이전 요청의 `radius_px` 대신 면적 비율로 반지름을 결정합니다.

실시간 상태의 `target_reference: parking_space_center`, `waypoint_target: parking_center`, `goal_px`는 칸 중앙을 가리킵니다. `road_goal_px`와 앞의 `road_waypoint_count`개 좌표는 기존 도로 검증 구간입니다. `parking_approach_px`는 그 진입점부터 중앙까지 이어 붙인 직선 픽셀 미리보기(`parking_approach_mode: straight_line_preview`)입니다. 이 마지막 구간에는 도로 마스크 조건을 적용하지 않으며 실제 충돌 회피·회전반경·주차 기동 검증으로 해석하지 않습니다. 기존 상단 5개 정적 파일의 계약은 그대로입니다.

새 최적 빈칸으로 변경할 때 도착 유지 시간을 초기화하고 `route_revision`, `replan_count`, `target_changes`를 갱신합니다. 같은 상태의 경로는 캐시합니다. 현재 목표가 free이며 반경의 두 배 이내면 유지하고, 반복 변경은 2초 간격으로 제한합니다. 현재 목표 occupied에는 이 제한 없이 대체 빈칸을 찾습니다. 수동 지정·자동 변경 해제·후보 없음·점유 만료에는 `status: blocked`, `guidance_available: false`, 빈 `waypoints`로 안내를 차단합니다. 마커가 없으면 현재 위치 경로를 표시하지 않으며 success 이후에는 목표를 유지합니다. 실제 cm 경로·모터 제어·주차 기동·도로 위 차량 장애물 회피는 이번 변경 범위에 포함하지 않습니다.

단, 유효한 로버 위치가 현재 도착 원 안에 들어오면 `arrival_committed: true`로 그 목표를 고정합니다. 이 시점 이후에는 occupied/unknown도 다른 칸으로 재선택하지 않고 blocked로 확인을 기다립니다. 목표가 고정돼도 다른 차량을 free로 바꾸거나 도착 유지 시간을 우회하지 않습니다. 검증된 로버 제외 결과로 free가 유지될 때 두 시점 위치 비교를 수행합니다. 새 테스트 시작 시 고정을 초기화합니다.

도착 판정은 `arrival_method: two_observation_comparison`입니다. `hold_seconds`의 기본값을 2초로 바꾸고 기존 요청 필드와 0.5~5초 허용 범위는 유지합니다. 비교 기준점과 마지막 새 관측 사이의 촬영 간격을 기존 `held_seconds`로 반환하며 연속 유효 시간의 합계를 뜻하지 않습니다. `comparison_anchor_px`, `comparison_displacement_px`, `comparison_max_age_seconds`를 추가합니다. 안정 반경은 기존 `min(5px, radius_px/3)`이고 최소 2개의 서로 다른 유효 관측을 요구합니다. `client_captured_at`이 있으면 검증된 촬영 시각을 서버 단조 시각으로 옮겨 비교하고, 없으면 수신 시각을 사용합니다. 중복 프레임·중복 또는 역순 촬영 시각·오래된 관측은 새 비교점으로 인정하지 않습니다.

현재 좌표의 200ms 만료·일반 미검출에는 현재 좌표·안내를 비우되 기준점을 보관합니다. `tracking_paused: true`의 `last_known_position_px`는 회색 참고점으로만 사용합니다. 조회·대기만으로 성공하지 않으며 재검출된 새 관측이 필요합니다. 기준점 보관 한도는 `max(5초, 2 × hold_seconds)`이고, 만료되면 `comparison_expired`로 다시 잡습니다. 두 시점 사이 미관측 이동은 확인할 수 없으며, 관측된 이동·원 이탈·모호/상이 ID·점유 차단·목표/지도/카메라/보정 변경에는 비교를 초기화하거나 시험을 무효화합니다. 모터 주행의 200ms TTL과 안전정지는 바꾸지 않습니다.

도착 진단 필드 `hold_reset_count`, `hold_reset_counts`, `last_hold_reset`은 비교 초기화 횟수·사유별 합계·마지막 초기화 직전 촬영 간격/관측 수/기록 시각을 제공합니다. 현재 사유는 `comparison_expired`, `marker_identity_uncertain`, `position_unstable`, `outside_arrival_region`, `position_correction_failed`, `occupancy_blocked` 및 목표·카메라·지도·사용자 중단 등입니다. 이전 `tracking_gap_too_long`·`hold_pause_budget_exceeded` 초기화는 사용하지 않으며 호환용 `hold_pause_seconds`는 0입니다. 반복 GET은 이미 초기화된 비교를 다시 세지 않고 성공 뒤에도 기록을 유지합니다. 새 시험을 시작하면 비웁니다. 구간 수집기는 테스트별 마지막 누적값만 합산합니다.

HTTP 지도 생성은 `scripts.http_map_server`가 수신 PNG에서 OCR 힌트를 새로 생성합니다. 기존 카메라 종횡비나 수동 힌트·전지 외곽을 기본으로 재사용하지 않습니다. 검증된 결과는 고정 폴더 `data/http_map_captures/latest/`에 덮어쓰고, 실패 진단은 `last_failed/`만 갱신합니다. 실패 시 직전 성공 지도를 보존합니다. `capture_id`는 기록용이고 실제 폴더는 응답의 `output_directory`를 사용합니다. 생성한 지도를 기본 지도·ROI·보정·점유와 연결할 때는 위 지도 식별자와 사진 해시 계약을 별도로 맞춰야 합니다. 카메라 이동 후 기존 ROI를 그대로 사용하면 안 됩니다.

기본 OCR 모드는 동일 캡처의 지도에서 5개 조건별 픽셀 경로도 생성합니다. 응답의 `route_generation`에 별도 성공/실패 상태와 결과 URL이 추가되며 기존 지도 필드는 유지합니다. 다운로드 JSON에도 동일한 지도 ID·사진 해시·ID 버전이 들어갑니다. `planning_mode: static_map`, `occupancy_checked: false`이며 실제 빈칸을 보장하지 않습니다. 끝점은 주차칸에 연결된 도로 노드입니다. 경로 실패 시 지도는 보존하고 미완성 경로는 게시하지 않습니다.

먼저 카메라를 고정하고 빈 주차장 사진을 저장합니다. 아래 모델 경로와 카메라 번호는 장치에 맞춰 바꿉니다. ROI 설정 창에서 칸마다 네 모서리를 순서대로 클릭하고 Enter로 확정합니다. R은 다시 지정, Esc는 취소입니다.

```powershell
$python = ".\.venv\Scripts\python.exe"
$model = ".\web\parkinghaeven\models\parking_cars.onnx"
& $python -m src.parking_detection.onnx_occupancy --model $model --camera 1 --save-frame archives/occupancy_setup/empty.png --output archives/occupancy_setup/initial.json
& $python -m src.parking_detection.configure_regions --image archives/occupancy_setup/empty.png --output archives/occupancy_setup/regions.json --verified-empty-reference
& $python -m src.parking_detection.onnx_occupancy --model $model --camera 1 --regions archives/occupancy_setup/regions.json --empty-reference archives/occupancy_setup/empty.png --output archives/occupancy_setup/current.json
& $python -m src.rover_control --points floor_points.json --occupancy archives/occupancy_setup/current.json --case 01_building_a
```

`--verified-empty-reference`는 실제로 빈 사진을 확인한 뒤 사용합니다. 마지막 두 명령은 TTL 안에 이어 실행합니다. 현재 ROI와 일치하는 빈 배경이 없으면 차량 미검출을 `free`로 처리하지 않습니다. 카메라 위치·해상도·크롭이 바뀌면 ROI를 다시 잡습니다.

## 점유 JSON

최종 실시간 `GET /api/parking-occupancy`는 아래처럼 `states`로 칸별 상태를 제공합니다. 예시는 일부 필드만 발췌한 것이며 실제 소비에는 같은 `capture_id`, `map_id`, `map_image_sha256`, `id_assignment_revision`도 필요합니다. `fresh`와 `age_seconds`, `ttl_seconds`를 함께 검사합니다.

```json
{"fresh":true,"age_seconds":0.1,"ttl_seconds":5.0,"states":{"space_1":"free","space_2":"occupied","space_3":"unknown"}}
```

아래 `spaces`·`schema_version: 0.1-draft` 형식은 별도 파일 기반 점유 도구의 예시입니다. 실시간 API의 `states` 구조와 구분합니다.

```json
{
  "schema_version": "0.1-draft",
  "map_id": "parking_map_real",
  "id_assignment_revision": "ocr-p-labels-v1",
  "map_image_sha256": "11c848278e4840493db5a799cd71a1f48cc1418daf47c02bbdc8f8b5e60b50cd",
  "observed_at": "2026-11-12T10:00:00+09:00",
  "spaces": [
    {"parking_space_id": "space_1", "status": "occupied", "confidence": 0.96},
    {"parking_space_id": "space_2", "status": "free", "confidence": 0.91}
  ]
}
```

시각은 예시입니다. 생산자가 실제 관측 시각을 넣고, 차량 탐지 점수와 칸 상태의 신뢰도를 구분합니다. 조건에 맞는 `free` 칸이 없으면 경로 생성이 중단됩니다. ~~ParkingHaeven의 이전 4:3 구역 매핑과 저장된 점유 boolean을 그대로 실시간 입력으로 사용~~하는 방식은 폐기했습니다. 새 웹 구역 JSON을 받아 현재 칸 ID와 다시 대조해야 합니다. 과거 저장 파일 재생은 오프라인 시험입니다.

## 경로와 로버 위치

웹 도착 시험은 같은 캡처의 `world/camera_position.json`이 있으면 기존 `CapturePose`의 높이 보정 결과를 바닥 지도 픽셀로 역투영해 `current_position_px`에 제공합니다. 파란 점·도착 거리·안정 유지·현재 위치 재탐색이 같은 보정 좌표를 사용하며, 목표 원과 거리 단위는 지도 픽셀을 유지합니다. `GET /api/arrival-tests`와 시험 상태에 선택 필드 `height_correction_applied`를 추가합니다. 적용 시 `position_reference`는 `height_corrected_marker_with_offset`이고 기본 오프셋은 `[0,0]cm`입니다. 원본 `/api/rover-pose`·`rover.corners_px`는 카메라 픽셀을 유지하므로 점유 박스 연결과 기존 cm 전송기에 보정이 중복 적용되지 않습니다.

저장값이 없으면 기존 영상 좌표 시험을 명시적으로 표시하고, 저장값이 잘못됐으면 시험 시작을 거부합니다. 시험 중 카메라 실측값·지도 보정 변경은 `invalidated / position_correction_changed`, 현재 관측의 보정 실패는 `position_correction_failed` 및 선택 필드 `position_correction_error`로 표시하고 현재 위치·판정 진행을 비웁니다. 관측 만료·반복 프레임·점유 차단 규약은 유지합니다.

통합 추적 계약: 보완 검출의 `rover.corners_px`는 ROI 확대를 되돌린 원본 카메라 좌표입니다. 기존 높이 보정·월드 cm 변환기는 이 현재 관측만 사용하며 `last_known_position_px`, `tracking_paused` 같은 웹 도착 참고 상태는 위치 입력으로 사용하지 않습니다. 웹의 두 시점 비교 기준점 보관이 모터 주행의 TTL을 연장하지 않습니다. `pose_sender`와 주행기의 0.20초 유효 시간 및 유실 시 정지는 그대로입니다.

십자로 계산한 전지 외곽은 영상 가로·세로 각각 2%의 작은 이탈만 허용합니다. 보정 보고서의 선택 필드 `paper_bounds`에는 원래 `projected_corners_px`, `tolerance_px`, `slightly_outside`를 기록합니다. 실제 종이 경계 검출이나 잘린 부분의 복원을 뜻하지 않으며, 독립 확인점 검증·사진 해시 검사는 그대로 적용합니다. 큰 범위 이탈은 계산 좌표·영상 크기를 포함한 오류로 차단합니다.

로버 실측 치수는 폭 15cm, 전체 길이 19cm입니다. 주행 제어 기준점은 좌우 구동 바퀴 축의 중간점이며 앞끝까지 9.5cm, 뒤끝까지 9.5cm입니다. 좌우 폭이 대칭이라고 가정하면 기준점에서 좌우 각각 7.5cm를 차지합니다. 현재 마커 면 높이는 12cm이고 마커 중심의 수평 위치는 주행 제어 기준점과 일치하며 중심 오프셋은 0cm입니다. 이 치수는 통로·주차칸·회전 공간 검사의 입력 기준으로 기록하며, 현재 경로 추종의 차체 외곽 충돌 검사는 후속 구현 대상입니다.

- 자동 보정에서는 빨간 십자 A~D의 실측 cm 좌표를 한 번 등록하고 같은 배치의 새 카메라 프레임에서 픽셀을 다시 검출합니다. 실물 주행에는 독립 확인점 E의 검증을 통과한 경로를 전달합니다. 기본 지도의 E는 A~D 안쪽에 있는 `space_5` 진입 도로와 EN–EX 도로의 교점입니다. 보정 보고서의 `validation`에는 교점의 시설 ID, 픽셀, 실측 cm, 변환한 cm, 오차가 기록됩니다. 캡처 PNG와 라벨 및 보정 보고서를 주행 경로와 함께 전달합니다. [자동 보정 실행 방법](RUN_GUIDE.md#카메라에서-빨간-십자-자동-검출)
- HTTP에서 `--marker-layout`를 사용하면 같은 캡처의 픽셀 경로를 재사용해 `latest/world/`에 보정 결과를 저장합니다. API의 `world_calibration.status`가 `verified`이면 주차칸 중앙까지의 cm 경로를 제공합니다. `route_generation`의 정적 픽셀 파일은 도로 진입점에서 끝나며, 웹의 실시간 도착 시험은 선택한 칸 중앙까지 별도 미리보기 구간을 연결합니다. [HTTP 자동 보정 실행 방법](RUN_GUIDE.md#같은-http-사진으로-cm-지도-만들기)
- `POST /api/aruco`, `GET /api/rover-pose`에서는 ID 7의 `rover.center_px`·`rover.heading_deg`를 카메라 픽셀과 영상 방향각으로 제공합니다. 목표 전송 주기는 100ms이며, 수신 후 200ms가 지나거나 마커를 잃으면 위치를 비웁니다. 로버 상단 마커를 월드 cm로 전달하려면 마커 높이와 로버 중심 오프셋의 실측 검증이 필요합니다.
- ArUco 전송은 원본 해상도의 JPEG 품질 0.92를 기본으로 하고 기존 `image/png`도 수신합니다. 이미지 디코딩 전 JPEG 헤더/PNG IHDR의 해상도 제한을 검사합니다. 지도 캡처 API는 계속 PNG만 받습니다. 브라우저는 인코딩 200ms 초과 시 전송을 버리고 HTTP 요청은 1초에 종료합니다. 좌표 만료는 계속 200ms이며 촬영 시각도 확인합니다. `detection_status`는 실제 검출 결과이고 `tracking_status`는 만료를 반영한 상태입니다. 늦은 프레임에서는 마커를 검출했어도 `rover:null`입니다. UI는 인코딩·전송/응답·서버 검출 시간을 분리 표시하고, 카메라 변경 도중의 프레임과 중복 영상 프레임을 재사용하지 않습니다.
- 검출은 native → 최근 0.75초 유효 위치 주변의 원본 2배 확대 ROI(`roi_2x`) → 대비 보정/2배 확대 ROI → 전체 대비 보정 순서로 보완합니다. ROI 힌트는 카메라 세션·원본 크기가 같을 때만 사용하고, 현재 영상에서 ID를 실제 디코딩합니다. 확대 좌표를 원본 픽셀 중심 규약으로 역변환합니다. 추가 보완 검출은 약 100ms 예산으로 제한하며 사전·ID·오류 보정 기준은 완화하지 않습니다. `detection_method`, `detection_attempts`, `rejected_candidate_count`, `recent_detection`은 진단 필드입니다. 최근 20프레임 비율은 ID 판독률이며 현재 위치 유효율과 다릅니다. 세션·해상도 변경 시 이력과 ROI 힌트를 비웁니다. 추가 필드 `detection_attempt_details`는 실제 검출 호출별 방법·검출기 인덱스·시간·ID·거부 수를, `fallback_budget_exhausted`는 예산에 따른 보완 검출 생략 여부를 나타냅니다. 기존 필드와 소비 인터페이스는 유지합니다.
- `GET /api/aruco-debug`(최근 입력)와 `?miss=1`(최근 누락)은 프레임 해시·수신 정보와 `frame_url`을 반환합니다. 반환된 이미지 URL은 진단 시점 이미지를 메모리에서 고정해 후속 프레임과 바뀌지 않습니다. 다음 진단 조회는 그 고정본을 교체합니다. `GET /api/aruco-frame?miss=1`은 최근 누락 원본입니다. 입력·누락·진단 각 한 장만 보관하고 이미지 파일을 누적하지 않습니다. 카메라 연결이 바뀌면 이전 누락·진단 캐시를 비웁니다.
- 구간 수집은 `python -m scripts.diagnose_aruco_tracking --label stationary|moving|arrival --duration 10`을 사용합니다(라벨은 셋 중 하나 선택). 실제 새 프레임의 검출률·수신 간격과 반복 GET의 stale를 분리합니다. 현재 구간의 마지막 누락 원본을 해시 검증해 로컬에 저장하며 라벨별 결과를 덮어씁니다. 2026-11-18 정지 92/92, 이동 포함 553/559·556/558 ID 판독을 확인했습니다. 이는 원본 ROI 확대 추가 전의 실물 기록이며 수정 후 연속 검출률·카메라 이동 후 새 맵의 도착 시험은 별도 확인합니다. 도착 GET도 촬영 후 200ms의 남은 유효 시간만 사용하고 수신 시각으로 TTL을 늘리지 않습니다.

- 지도에서 경로를 선택할 때는 픽셀 그래프를 사용합니다. 로버 경로 생성 시 웨이포인트와 간선·경로 길이를 cm로 변환하고, 최종 점을 선택한 주차칸 중앙으로 둡니다.
- 주행 파일은 `coordinate_frame: world`, `unit: cm`, `origin: paper_top_left`, `calibration_verified: true`와 `waypoints: [[x, y], ...]`를 사용합니다. `world_estimate`는 확인용 미리보기입니다.
- 별도 위치 전송기 `pose_sender`를 실행하는 기존 경로에서는 같은 노트북의 UDP `127.0.0.1:8766`으로 약 0.10초마다 위치를 보냅니다. `captured_monotonic_s`와 0.20초 유효 시간을 검사합니다. 최종 웹 주행기는 HTTP 관측을 직접 사용합니다.
- `src.rover_control.pose_sender`는 주행 전에 검증·저장한 바닥 변환식을 읽고, ArUco API가 보내는 로버 마커의 원본 픽셀 위치·방향을 월드로 바꿉니다. 웹캠 원본과 지도 PNG의 같은 비율 크기 차이를 반영합니다. 같은 구도에서 십자가 가려져도 변환식을 재사용합니다. 위치 메시지에는 `map_image_sha256`과 `id_assignment_revision`도 포함하며 주행기가 경로와 대조합니다. `--preview-only`로 위치를 확인할 수 있습니다.
- 기존 `drive --route`는 시작 시 지정한 정적 cm 경로를 읽습니다. 웹 주행기 `apps/qrover_encoder/web_drive.py`는 `/api/rover-pose`의 `arrival_test.parking_space_id`와 `/api/parking-occupancy`를 읽습니다. 같은 캡처에서 높이 보정한 마커 중심 한 점을 출발점으로 삼고, 바닥 Homography로 변환한 도로 그래프를 따라 선택한 칸 중심까지 주행합니다. 같은 테스트에서 경로 버전이 증가하면 제동 후 경로를 교체합니다. 추적 유실 시 제동하고 새 관측으로 재개합니다. 새 테스트·지도·조건, 웹 Stop, 점유 만료, MCU·통신 오류에는 종료합니다. 기본 실행은 사전 검사이며 최종 App Lab 앱에는 사전 검사·실주행 모두 `--encoder-drive`를 사용하고, 실주행에 `--drive`를 추가합니다. 최종 수신 앱은 엔코더 ON·ToF OFF이며 전진 1~5펄스·회전 1~2펄스의 `step` 명령을 처리합니다. 각 동작 뒤 새 ArUco 관측으로 보정합니다. 2026-11-25 사용자가 실물 주행 정상 동작을 확인했습니다. 모터는 마커 중심이 목표 중심의 기본 2cm 반경에 들어온 첫 관측에서 정지합니다. [실행](../apps/qrover_encoder/README_KO.md)
- 높이 보정에는 `--camera-position-cm X Y Z`로 전지 원점 기준 렌즈 중심의 실측 위치를 입력합니다. X·Y는 렌즈에서 수직으로 내린 점이며 카메라가 바라보는 화면 중심점과 다릅니다. Z는 전지 표면부터 렌즈까지 수직 높이로, 전지 밖 X·Y와 음수 좌표도 허용합니다. `--marker-height-cm`에 지정한 값 또는 저장값이 적용되며 기본값은 12cm입니다. Z는 적용한 마커 높이보다 커야 합니다. 바닥 투영점 Q를 `C_xy + (1-h/C_z)*(Q_xy-C_xy)`로 높이 평면에 옮긴 뒤, `--center-offset-cm` 기본 `[0, 0]cm`를 적용해 구동 바퀴 축 중간점을 계산합니다. 카메라 이동 후 위치를 다시 측정하고 지도를 재보정합니다. 구도 변경의 자동 감지는 없습니다. [측정·실행](RUN_GUIDE.md#보정된-cm-위치를-주행-프로그램에-보내기)
- 렌즈의 실측 X·Y·Z와 마커 높이는 캡처별 `world/camera_position.json`에 저장합니다. 명시적 `--camera-position-cm` 입력은 검증 후 현재 캡처에 설정을 저장하고, 생략하면 저장값을 사용합니다. 캡처 보고서·보정 파일의 SHA-256이 달라지면 재입력을 요구합니다. 과거 기록의 실측 숫자를 새 구도에 자동 이식하지 않습니다.
- 높이 보정된 UDP 위치는 기존 월드 cm 계약을 유지하고 `position_reference: height_corrected_marker_with_offset`, `height_correction_applied: true`, `marker_height_cm`, `camera_position_cm`을 추가합니다. 주행기의 기존 좌표·지도 식별자 소비는 유지합니다. 웹의 `/api/rover-pose`는 상단 마커의 원본 카메라 픽셀을 제공하고, 도착 시험은 저장된 카메라 실측값이 있을 때 높이 보정 결과를 지도 픽셀로 역투영합니다. CLI의 높이 미보정 모드는 `--floor-projection-only --preview-only` 진단으로 제한하며 UDP를 전송하지 않습니다. 마커는 전지와 평행해야 하며 기울기·전방 부착 오차와 렌즈 왜곡은 별도로 확인합니다. 로버 마커 유실·중복, 관측 만료, 통신 오류, 카메라 세션·해상도 또는 기준 지도 불일치, 전송기 종료에는 기존대로 `lost`를 보냅니다.

```json
{"type":"pose","map_id":"parking_map_real","coordinate_frame":"world","unit":"cm","origin":"paper_top_left","x_cm":8.95,"y_cm":40.06,"heading_deg":0.0,"captured_monotonic_s":12345.6}
```

### 기존 속도·UDP 주행의 별도 계약

이 절은 `src.rover_control.drive`와 `apps/q_rover_receiver/`를 사용하는 기존 구현입니다. 최종 엔코더 앱의 `step/poll/stop` 형식과 혼용하지 않습니다. 위치 전송기가 추적을 잃으면 `{"type":"lost","map_id":"parking_map_real"}`을 보냅니다. 이 기존 수신기도 TCP 8765를 사용하지만 속도 명령의 `seq`는 응답 `applied_seq`로 확인합니다.

```jsonl
{"type":"drive","seq":1,"linear_cm_s":6.0,"angular_deg_s":-20.0}
{"type":"status","applied_seq":1,"state":"moving"}
{"type":"stop","seq":2,"reason":"goal_reached"}
{"type":"status","applied_seq":2,"state":"stopped"}
```

배선·모터 보정·정지 조건은 [UNO Q 수신 앱](../apps/q_rover_receiver/README.md)을 참고합니다. 실주행은 실측 보정과 위치·정지 시험 후 출발점 근처의 짧은 직선부터 진행합니다.

### 위치 진단 파일과 실시간 API

CLI HTTP 서버의 ArUco·도착 `latest.json`은 비동기 진단 사본입니다. 실시간 소비자는 기존 `/api/rover-pose`·`/api/arrival-test`를 사용합니다. 기록 중인 상태 외에 최신 대기 한 개만 보관하고 중간 기록을 합치며, 관측 시각·지도 ID·현재 위치를 기록 완료 시각에 맞춰 갱신하지 않습니다. 파일을 직접 읽는 도구도 원래 촬영·수신 시각과 200ms TTL을 검사해야 합니다. 추적 파일·도착 파일의 기록 순서가 서로 일치한다는 계약은 없으므로 두 사본을 같은 프레임으로 가정하지 않습니다.

추가 선택 필드 `persistence`, `arrival_test.persistence`의 `mode: async_latest`, `pending`, `writing`, `submitted_version`, `written_version`, `coalesced`, `last_write_ms`, `last_error`는 기록 진단입니다. 저장 오류는 `persistence_warning`에도 제공하고 이전 파일을 보존합니다. 기록 버전·완료 시간은 위치 최신성이나 주행 허가로 사용하지 않습니다. 기존 위치·도착 필드와 안전정지는 유지합니다. `tracking_timing_ms.save_ms`·`arrival_test.timing_ms.save_ms`는 응답 경로가 기다린 기록 등록 시간이며 실제 백그라운드 파일 시간은 `last_write_ms`로 구분합니다. 프로그램에서 `handler_for()`를 직접 조합하는 경우 동기 기록이 기본이고 `async_diagnostics=True`를 선택한 호출자가 종료 시 `close_diagnostics()`를 호출합니다.

## Git 작업

담당 기능 브랜치는 최신 `main`에서 분기하고, 기능별로 테스트한 뒤 PR을 올립니다. 팀원에게는 변경 목적, 실행 명령·결과, 영향받는 데이터 규칙, 남은 실물 확인을 전달합니다. 모델·카메라 원본·실행 로그·`archives/`는 로컬에서 관리합니다.
