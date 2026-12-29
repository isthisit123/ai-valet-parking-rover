# Q-ROVER — AI Valet Parking Rover

지도 사진에서 주차칸과 도로를 찾고, 빈칸까지 경로를 계산해 Q-ROVER에 전달합니다. **로컬·HTTP PNG → OCR 힌트 → 의미 지도 → 조건별 경로**와 검증된 cm 경로·ArUco 위치 변환을 구현했습니다. [엔코더 주행기](apps/qrover_encoder/README_KO.md)는 웹의 최신 목적지·점유·ArUco 위치를 받아 UNO Q에 연결합니다. 2026-11-25 사용자가 실물 주행 정상 동작을 확인했으며, 해당 App Lab Export와 소스를 최종 수신 앱으로 반영했습니다. 상세 검증 기록은 [로드맵](docs/ROADMAP.md)에 있습니다.

| 문서 | 내용 |
| --- | --- |
| 이 README | 처음 설치, App Lab Import, 웹캠·핫스팟 실행, 목적지 선택과 주행 |
| [수신 앱 안내](apps/qrover_encoder/README_KO.md) | 최종 앱 파일, 배선·PWM, 추종·정지 조건, 통신 오류와 시험 명령 |
| [발표용 기술 가이드](docs/PRESENTATION_TECHNOLOGY.md) | 종이 지도·ONNX 차량 인식부터 좌표 보정, 목적지 재선택, 엔코더 주행까지의 원리와 코드 |
| [팀 통합 가이드](docs/TEAM_GUIDE.md) | 지도 ID·좌표계·API와 최종 엔코더 통신 계약 |
| [로드맵](docs/ROADMAP.md) | 최종 완료 상태, 실제 확인 범위와 남은 한계 |
| [개발 이력·인수인계](docs/PROJECT_HANDOFF.md) | 이전 설계, 회차별 검증과 과거 계획 |

## 최종 버전 실행 순서 — App Lab·핫스팟·웹캠 1번

Windows PC에 Python(`py` 명령), Git, Arduino App Lab을 준비합니다. 명령은 저장소 루트의 PowerShell에서 실행합니다. PC와 UNO Q를 같은 핫스팟에 연결하고 App Lab에서 해당 보드를 선택합니다. 보드의 현재 IP는 App Lab에서 확인하며 개인 핫스팟 IP·SSID·비밀번호는 저장소에 기록하지 않습니다.

**0. 처음 한 번 — 저장소 받기와 requirements 설치.** 아직 저장소가 없다면 원하는 작업 폴더의 PowerShell에서 아래 두 줄을 실행합니다. 이미 받은 폴더가 있다면 그 폴더에서 다음 설치 명령부터 진행합니다.

```powershell
git clone https://github.com/isthisit123/ai-valet-parking-rover.git
cd ai-valet-parking-rover
```

웹 서버·카메라·주행기는 `.venv`에, 웹 지도 생성에 필요한 OCR은 `.venv-ocr`에 설치합니다. **웹에서 새 지도를 만들려면 두 requirements 파일을 모두 설치해야 합니다.** 두 환경은 OpenCV 의존성을 분리하므로 하나로 합치지 않습니다.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt

.\.venv\Scripts\python.exe -m venv .venv-ocr
.\.venv-ocr\Scripts\python.exe -X utf8 -m pip install -r requirements-ocr.txt
```

이 명령은 PC Python 환경을 준비합니다. App Lab 앱은 다음 단계에서 보드에 Import·Run합니다. 아래 명령은 Python 실행 파일을 직접 지정하므로 가상환경 활성화나 PowerShell 실행 정책 변경은 필요하지 않습니다. 웹 서버와 주행기를 실행하는 각 PowerShell 창도 저장소 루트에서 시작합니다.

1. **App Lab 앱 준비 및 Run.** App Lab의 앱 가져오기(Import) 기능에서 **저장소 안의 `apps/qrover_encoder/q_rover_encoder_receiver.zip` 파일**을 선택하고 **Q-ROVER Encoder Receiver**를 엽니다. ZIP을 풀어서 개별 `main.py`를 가져오는 방식이 아닙니다. 이 ZIP과 `apps/qrover_encoder/q_rover_encoder_receiver/` 소스는 최종 Export의 같은 버전입니다. Run 후 Python 콘솔의 `Q-ROVER TCP 8765 | MCU stopped | step / timed_step`를 확인하고 앱을 실행 상태로 둡니다. 기존에 가져온 앱은 저장소 파일을 바꿔도 자동 갱신되지 않으므로 최종 ZIP을 다시 Import합니다.
2. **첫 번째 PowerShell에서 웹 서버 실행.** 외장 웹캠 번호가 1인 환경의 명령입니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.http_map_server --port 8001 --camera-index 1 --marker-layout assets/maps/parking_map_real_markers.json
```

`DICT_4X4_50`의 ID 6 마커를 마커 오른쪽 축에서 시계 방향 90°가 로버 전방이 되도록 부착했다면 아래 명령을 실행합니다. 주행기는 시작할 때 웹 서버에 설정된 마커 ID를 읽습니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.http_map_server --port 8001 --camera-index 1 --marker-layout assets/maps/parking_map_real_markers.json --rover-marker-id 6 --marker-front-offset-deg 90
```

3. **웹에서 지도와 목적지 준비.** [ParkingHaeven](http://localhost:8001)을 열고 카메라 시작 → 현재 렌즈 위치·마커 높이 입력 → 로버를 치운 빈 지도 PNG 전송·맵 생성 → cm 보정 검증 → 주차칸 경계 확인·저장 → 감시 모드 순서로 진행합니다. 마커가 보이는 로버를 놓고 원하는 빈칸을 직접 선택한 뒤 **테스트 시작**을 누릅니다. 실행마다 현재 테스트의 `parking_space_id`를 읽으므로 특정 주차칸을 코드에 고정하지 않습니다.
4. **두 번째 PowerShell에서 보드 주소 입력 및 사전 검사.** 실측 윤거는 좌우 바퀴 중심 간 거리 15cm입니다. 아래 사전 검사는 보드에 연결하거나 모터 명령을 보내지 않습니다.

```powershell
$roverHost = Read-Host '보드의 핫스팟 IP 주소'
.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\web_drive.py --rover-host "$roverHost" --track-width-cm 15 --encoder-drive
```

5. **같은 PowerShell에서 실주행.** 목적지 ID·중심 좌표와 관측된 출발점을 확인한 뒤 실행합니다. 최종 MCU는 엔코더 `step` 방식이므로 `--encoder-drive`를 포함합니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\web_drive.py --rover-host "$roverHost" --track-width-cm 15 --encoder-drive --drive
```

6. **정지 및 다음 실행.** 웹 **테스트 중단** 또는 주행 터미널 **Ctrl+C**로 정지합니다. 마커가 잠시 사라지면 제동한 채 기다리고 같은 테스트의 새 관측에서 자동 재개합니다. 마커 중심이 목표 중심의 기본 2cm 반경에 들어오면 방향과 무관하게 정지합니다. 새 테스트를 시작했거나 통신·MCU 오류로 종료됐다면 원인을 확인하고 실주행 명령을 다시 실행합니다.

수신 앱은 HC-020K 엔코더 D2/D7, 모터 D5/D3·D6/D9, 왼쪽 극성 `1`·오른쪽 `-1`, PWM `150`을 사용합니다. 전방 VL53L0X를 장착했다면 App Lab에 `apps/qrover_encoder/q_rover_encoder_receiver_tof_resume.zip`을 Import하고 같은 웹 서버와 실주행 명령을 사용합니다. 이 앱은 전방 거리가 12cm 이하이거나 측정값이 무효·만료되면 제동합니다. 15cm 이상인 유효 측정값이 3회 연속 들어온 뒤 새 ArUco 관측으로 주행을 재개합니다. 기본 ZIP은 ToF가 꺼져 있습니다. USB/ADB 연결과 상세 동작은 [수신 앱 안내](apps/qrover_encoder/README_KO.md)를 참고하세요.

실행 중 생성되는 카메라 사진·보정 JSON·진단 로그는 PC에 남으며 Git에서 제외합니다. 기본 지도 입력·기준점·graph/semantic·차량 ONNX 모델은 배포에 포함합니다. 새 PC에서는 현재 카메라 세션으로 지도 생성과 보정을 다시 수행합니다.

## 실행 중 자주 확인할 사항

| 상황 | 확인할 내용 |
| --- | --- |
| App Lab 앱 선택 | 최종 Import 파일은 `apps/qrover_encoder/q_rover_encoder_receiver.zip`입니다. 다른 수신 앱의 속도 명령과 혼용하지 않습니다. |
| 목적지가 예상과 다름 | 원하는 빈칸을 웹에서 직접 선택해 테스트를 시작하고, 터미널의 목적지 ID를 확인합니다. |
| 마커 관측 대기 | 같은 테스트에서는 새 관측이 돌아오면 재개합니다. 웹캠 영상·마커 가림·촬영 후 200ms 만료를 확인합니다. |
| 웹 응답 대기 | 제동 상태에서 최대 1초간 웹 위치·점유 조회를 재시도합니다. 같은 테스트의 새 위치와 유효한 점유를 확인한 뒤 재개합니다. |
| MCU fault 또는 보드 응답 시간 초과 | 같은 시각의 App Lab Python 콘솔과 MCU 상태를 확인합니다. 종료 후 상태를 복구하고 다시 실행합니다. |
| 웹 성공과 모터 종료가 다름 | 웹의 픽셀 도착 시험과 PC의 2cm 도착 판정은 별개입니다. PC 터미널의 모터 주행 완료를 확인합니다. |

웹 주행 경로는 마커 중심 한 점을 기준으로 계산합니다. ToF용 앱의 센서 감시 범위는 로버 전방입니다. 실물 동작과 자동 시험의 범위는 [로드맵](docs/ROADMAP.md)에 정리했습니다.

## 자연어로 주차 조건 선택

저장소 루트 `.env`의 `MINDLOGIC_API_KEY`에 베이즈 키를 설정합니다. `MINDLOGIC_MODEL` 기본값은 `gpt-6.1-terra`, `MINDLOGIC_BASE_URL` 기본값은 `https://factchat-cloud.mindlogic.ai/v1/gateway`입니다. `.env`는 Git에서 제외합니다.

지도를 생성하고 감시 모드를 켠 뒤 **로버 도착 판정 테스트**에서 “P4를 빼고 B 건물에서 두 번째로 가까운 일반석”을 입력합니다. **조건 해석 → 필수 조건·선호·순위와 후보 확인 → 조건 적용 → 테스트 시작** 순서로 진행합니다. “P2에 주차해 줘”처럼 칸을 직접 지정할 수도 있습니다.

- 필수 조건은 최신 빈칸 여부, 주차칸 유형, 제외할 칸입니다. 유형을 생략하면 일반석을 검색하며, 장애인석을 선택하면 적용 전에 유형을 확인합니다.
- A/B 건물은 지도에서 건물 영역까지의 직선거리, 입구·출구는 도로 최단거리로 정렬합니다. “B 건물 우선, 같은 거리면 출구”처럼 뒤 선호는 앞선 거리 값이 같은 후보에 적용합니다.
- “두 번째로 가까운 곳”은 조건에 맞는 빈칸 중 2번째입니다. “전체에서 두 번째인 칸이 비어 있으면”은 유형·제외 조건을 적용한 전체 칸에서 먼저 순위를 정합니다. 요청한 순위의 빈칸을 사용할 수 없으면 그 사유를 표시합니다.
- 적용한 후보가 계속 빈칸이면 유지합니다. 시작 전에 점유되면 새 후보를 확인합니다. 주행 중에는 목적지 점유가 확인되고 자동 변경이 켜져 있을 때 같은 조건과 순위로 다시 계산합니다. 점유가 미확인·만료되면 경로 안내를 차단합니다. 칸 직접 지정과 도착 영역 진입 후에는 목표를 고정합니다.

## 개발자 검증

아래 시험은 모의 카메라·localhost 통신 또는 호스트 C++를 사용합니다. 실제 보드 업로드나 모터 구동은 하지 않습니다. 마지막 코드 정리에서 Python 184개·웹 주행 58개·통신 15개와 호스트 펌웨어 검사 45개/42개가 통과했습니다. 저장 캡처를 사용하는 일부 시험은 새 clone에서 해당 로컬 기록이 없으면 skip하며, C++ 시험에는 컴파일러가 필요합니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p 'test_*.py' -q
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s apps/qrover_encoder/simulation -p 'test_*.py' -q
.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\simulation\check_interfaces.py
.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\simulation\check_firmware.py
```

## 상세 지도 생성·위치 진단·기존 도구

기본 실주행은 위 실행 순서를 사용합니다. 아래에는 오프라인 지도 생성, 브라우저 카메라 모드, 위치 표시·UDP 전송, 기존 정적 경로 주행과 픽셀 도착 시험을 보존했습니다. 각 절차는 별도의 진단·호환 경로이며 최종 웹 주행에 모두 실행할 필요는 없습니다. 카메라를 사용하는 별도 도구를 기본 웹 서버와 동시에 실행하지 않습니다.

<details>
<summary>상세 사용법 펼치기 — 지도·보정·ArUco 진단 및 기존 주행 도구</summary>

## Python 웹캠으로 백그라운드 감시

내장 ParkingHaeven 웹의 기본 카메라 입력은 Python입니다. 아래 명령으로 서버를 켜고 웹에서 **카메라 시작**을 누르면 OpenCV가 장치를 한 번 엽니다. 기본 장치 번호는 0이며 외장 카메라가 1번이면 숫자를 바꾸세요.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.http_map_server --port 8001 --camera-index 0 --marker-layout assets/maps/parking_map_real_markers.json
```

1. [ParkingHaeven](http://localhost:8001)을 Ctrl+F5로 열고 **카메라 시작**을 누릅니다. 빈 전지를 촬영하고 현재 렌즈 좌표를 입력한 뒤 **현재 화면 PNG 전송 · 맵 생성**을 누릅니다. Python이 최신 원본 프레임을 PNG로 만들어 기존 OCR·경로·cm 보정 흐름에 전달합니다.
2. 여섯 칸의 경계를 확인하고 필요하면 수정·저장한 뒤 **감시 모드**를 선택합니다. 서버는 해당 카메라 세션과 캡처의 경계를 검증하고, 차량 ONNX와 같은 프레임의 ArUco 관측으로 점유를 갱신합니다. 추론 오류는 unknown입니다. 기존 free 확인(2초 이상·3관측), 점유 TTL 5초, 위치 TTL 200ms를 적용합니다.
3. 웹을 최소화해도 Python은 새 관측을 처리합니다. JPEG는 화면 표시용이며 원본 프레임에서 ArUco와 차량을 분석합니다. 창을 복원하면 같은 웹 화면에 결과가 표시됩니다. 페이지를 닫아도 서버와 카메라는 계속 작동합니다. **설정 모드**는 점유 감시를 중지하고 **카메라 중지** 또는 서버의 Ctrl+C는 카메라를 해제합니다. 카메라를 다시 열면 새 세션으로 맵을 다시 생성하세요.
4. 현장 비교는 모터를 연결하지 않은 상태에서 별도 터미널로 아래 명령을 실행하고 처음 10초는 전면, 다음 10초는 최소화, 마지막 10초는 복원해 측정합니다. JSON의 `samples`에서 각 구간의 고유 `frame_id`, 촬영 시각, 검출·만료 상태를 대조하세요. 로버 실행 명령과 `/api/rover-pose`, `/api/parking-occupancy` 계약은 기존과 같습니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.diagnose_aruco_tracking --label stationary --duration 30 --output-dir data/rover_runs/aruco/background_check
```

카메라 프레임이 분석 목표 주기보다 느리면 새 프레임 도착 알림으로 ArUco 분석을 시작합니다. 프레임이 없는 동안 분석 주기를 반복 대기하며 생기는 추가 지연을 줄이고, 빠른 카메라에서는 설정된 분석 주기를 적용합니다. 적용하려면 서버를 재시작하고 새 카메라 세션으로 지도를 다시 생성하세요.

이미지·동영상 파일은 기존 웹 입력을 사용합니다. 브라우저 웹캠과 JPEG 업로드 방식을 쓰려면 `--camera-index` 대신 `--browser-camera`를 지정합니다. 아래 문서의 브라우저 JPEG Worker·인코딩 지연 안내는 이 모드에 해당합니다. 외부 `--web-root`의 기존 웹도 브라우저 입력을 사용합니다.

## 다른 PC에서 받기

이 브랜치는 웹 실행에 필요한 `web/parkinghaeven/`과 실제 차량 모델 `web/parkinghaeven/models/parking_cars.onnx`를 포함합니다. 모델은 약 12.7MB의 일반 Git 바이너리이며 Git LFS 설치나 별도 모델 다운로드가 필요하지 않습니다. SHA-256과 입출력 규약은 [모델 정보](web/parkinghaeven/models/manifest.json)에 기록했습니다. 별도 `ParkingHaeven` 폴더 없이 아래 설치 절차 후 저장소 루트에서 실행합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.http_map_server --port 8001 --marker-layout assets/maps/parking_map_real_markers.json
```

[localhost:8001](http://localhost:8001)에서 카메라를 시작합니다. Python 카메라 모드에서는 감시를 시작할 때 서버가 차량 모델을 로드하고 실패 원인은 화면에 표시합니다. 웹 스타일과 브라우저 입력용 ONNX Runtime Web 1.22.0은 기존 CDN을 사용합니다. `--web-root`로 별도 웹을 지정해도 해당 폴더에 `parking_cars.onnx`가 없으면 포함된 모델을 제공합니다. 개인별 최신 캡처·카메라 보정은 새 PC에서 다시 생성해야 합니다.

최종 앱의 사전 검사에는 `python apps/qrover_encoder/web_drive.py --encoder-drive`를 사용하며 모터에 연결하지 않습니다. 실물 설정과 USB/Wi-Fi 실행은 [엔코더 실행 안내](apps/qrover_encoder/README_KO.md)를 따르세요.

## 기본 지도

- `assets/maps/parking_map_real.png`가 기본 지도입니다. `parking_map_ocr.png`에서 종이 바깥만 흰색 처리했습니다. 원본 해상도와 내부 픽셀은 같습니다. 외곽 설정은 [parking_map_real_preparation.json](assets/maps/parking_map_real_preparation.json)에 있습니다.
- 이름표는 건물 **A/B**, 입구 **EN**, 출구 **EX**, 주차칸 **P1~P6**입니다. `P3`·`P6`은 파란색 장애인석이고 나머지는 초록색 일반석입니다. 도로는 빨강, 건물과 출입구는 검정입니다.
- OCR 라벨, 카메라 구역, 점유 JSON, 경로는 같은 지도 ID·칸 ID 버전·기준 사진 해시를 사용합니다. [팀 통합 규칙](docs/TEAM_GUIDE.md#통합-기준-지도점유경로)

## 설치 및 지도 생성

저장소 루트에서 최초 한 번 실행합니다. 이미 준비된 가상환경이 있으면 해당 Python을 사용하세요.

```powershell
py -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -X utf8 -m pip install -r requirements.txt

& $python -m venv .venv-ocr
& .\.venv-ocr\Scripts\python.exe -X utf8 -m pip install -r requirements-ocr.txt
```

새 사진을 `assets/maps/parking_map_new.png`로 저장한 뒤 실행합니다.

```powershell
& $python -m scripts.generate_map --map-id parking_map_new --replace
```

OCR이 시설 10개의 좌표를 추출해 `assets/maps/parking_map_new_labels.json`을 만듭니다. 색상 영역과의 매칭이 성공하면 `data/maps/parking_map_new/`에 `graph.json`, `graph_preview.png`, `semantic.json`을 저장합니다. 같은 ID로 재실행하면 같은 위치의 결과를 갱신합니다. OCR 실패나 매칭 오류가 나면 이전 결과를 보존하고, 상세 기록은 `data/ocr_building_tests/`에 남깁니다.

기존 기본 지도에서 시험하려면 `--map-id parking_map_real --replace`를 사용합니다. 종이 바깥과 검은 시설이 붙어 보이는 사진은 원본과 해시가 일치하는 외곽 설정을 자동 사용하거나 `--paper-preparation <파일>`을 지정합니다.

### 웹캠으로 촬영하고 지도 생성

주차장 전체와 시설 이름표가 카메라에 보이도록 맞춘 뒤 실행합니다. `--camera`만 입력하면 1번 카메라를 엽니다. 다른 카메라를 사용하려면 `--camera 0`처럼 번호를 지정합니다.

```powershell
& $python -m scripts.generate_map --camera --map-id parking_map_capture --replace
```

OpenCV가 촬영한 PNG로 OCR과 지도 생성을 실행합니다. Windows에서는 DirectShow로 카메라를 열고, 15초 동안 촬영이 완료되지 않으면 오류를 표시합니다. 검증에 성공하면 `assets/maps/parking_map_capture.png`, 대응 라벨 JSON과 `data/maps/parking_map_capture/`를 같은 이름으로 갱신합니다. 촬영이나 검증이 실패하면 직전 결과를 보존합니다.

## cm 경로 미리보기

### 카메라에서 빨간 십자 자동 검출

[기준점 설정](assets/maps/parking_map_real_markers.json)의 `markers_cm`에 십자 교차점의 실측 좌표를 한 번 입력합니다. 전지 왼쪽 위에서 오른쪽·아래쪽으로 잰 `[x, y]` cm를 씁니다. 전지와 십자의 배치가 그대로면 카메라를 바꿔도 이 값을 재사용합니다.

- 현재 사진의 A는 입구 위, B는 출구 쪽 도로 위, C는 P4 오른쪽, D는 입구 쪽 도로 아래의 십자입니다. A~D가 외곽에서 왼쪽 위부터 시계 방향으로 보이도록 촬영하세요. 전지 전체가 화면에 들어오고 십자는 빨간 도로와 떨어져 있어야 합니다.
- 기본 지도에서 확인점 E는 **P5로 연결되는 도로와 EN–EX 도로의 교점**입니다. 두 도로 중심선이 만나는 지점의 실측 `[x, y]` cm를 `junction_check.world_cm`에 입력합니다. `junction_check.parking_space_id`는 `space_5`입니다. 프로그램은 시설 ID와 도로 그래프로 교점의 픽셀 좌표를 찾고, A~D로 계산한 변환의 오차를 기본 1 cm 기준으로 확인합니다.
- 다른 지도의 확인점은 `markers_cm.E`에 A~D 안쪽에 붙인 독립 빨간 십자의 실측 좌표로 지정할 수 있습니다. 확인점 설정을 생략하면 cm 추정 미리보기를 생성합니다.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -X utf8 -m src.rover_control --marker-layout assets/maps/parking_map_real_markers.json --camera 1
```

카메라 번호는 연결한 장치에 맞춥니다. 저장한 사진으로 실행할 때는 `--camera 1` 대신 `--image <카메라 PNG 경로>`를 지정합니다. `--calibration-only`로 보정 결과까지만 확인할 수 있고, 도로 교점 확인에는 이 옵션을 사용해도 OCR과 도로 그래프 처리가 필요합니다. 실행 폴더에는 촬영 PNG, 자동 검출한 `floor_points.json`, 보정 결과가 저장됩니다. 전체 실행에서 E 검증을 통과하면 같은 폴더의 `routes/`에 주행용 `*_cm.json`이 생성됩니다. 사진과 라벨 해시 검증에 필요한 파일들이므로 실행 폴더 구조를 함께 유지하세요.

이번 촬영의 cm 지도는 터미널에 출력된 실행별 `cm_preview` 경로에서 확인합니다. 모든 경로가 생성되면 공용 cm 지도 폴더도 갱신됩니다. 기본 시설 인식에 실패하면 같은 사진에 어두운 영상용 색상 기준을 적용해 한 번 더 시도합니다. 실패 원인과 각 시도의 OCR 결과는 터미널과 실행별 `ocr` 폴더에 남습니다.

### 등록된 PNG의 기존 보정 입력 사용

```powershell
& $python -m src.rover_control --points floor_points.json
```

현재 기본 지도 결과는 `data/rover_runs/cm_preview/parking_map_real/`에 나옵니다. `floor_points.json`은 현재 기본 PNG에 대응합니다. 다른 사진으로 바꿨다면 해당 사진의 기준점 파일을 사용하세요.

전지 모서리만 쓴 결과는 `world_estimate` 미리보기입니다. 같은 PNG에서 실측 기준점 4개를 등록하고 검증을 통과하면 실행별 폴더에 주행용 `*_cm.json`도 생성합니다. 로버 설치·배선은 [수신 앱 가이드](apps/q_rover_receiver/README.md), 위치와 경로 규약은 [팀 가이드](docs/TEAM_GUIDE.md#경로와-로버-위치)를 참고하세요.

## 웹에서 PNG 전송

```powershell
$webRoot = ".\web\parkinghaeven"
& $python -m scripts.http_map_server --web-root $webRoot --port 8001
```

[localhost:8001](http://localhost:8001)에서 **현재 화면 PNG 전송 · 맵 생성**을 누릅니다. 서버는 `POST /api/map-capture`로 원본 PNG를 받아 **로컬 명령과 같은 OCR 지도 생성**을 실행합니다. 고정 폴더 `data/http_map_captures/latest/`의 `source.png`, `labels.json`, `graph.json`, `graph_preview.png`, `semantic.json`, `report.json`을 검증 성공 시 덮어씁니다. OCR 기록도 `ocr/report.json`, `ocr/preview.png`의 고정 파일명으로 저장하며 회차 폴더를 누적하지 않습니다. 실패 원본·진단 자료는 고정 폴더 `last_failed/`만 갱신하고 직전 성공 `latest/`와 기본 지도는 보존합니다. 과거에 생성한 회차 폴더는 삭제하지 않습니다.

새 사진의 A/B, P1~P6, EN/EX를 읽으므로 이전 카메라 매핑·종횡비·외곽 좌표를 기본으로 재사용하지 않습니다. 입력 PNG의 크기·방향·바이트를 보존하며 원근 보정은 별도입니다. 주차장 전체와 이름표가 보여야 하고, 색상 영역 매칭도 통과해야 합니다. OCR Python은 `.venv-ocr`를 자동 선택하며 다른 환경은 `--ocr-python <Python 경로>`로 지정합니다. 예전 고정 구도 흐름이 필요한 경우에만 `--legacy-hints`를 명시합니다.

전체 프레임에서 건물 이름표를 놓치면 검은 시설을 더 어두운 기준으로 재검출해 영역·글자 확대 OCR을 시도합니다. 회색 바닥뿐 아니라 어두운 나무 바닥과 검은 시설이 이어진 사진도 단계적으로 분리해 다시 읽습니다. OCR 신뢰도 기준을 낮추거나 `8`을 B로 바꾸지는 않습니다. 실물 사진의 어두운 초록색 검출 기준은 디지털 지도와 별도로 관리합니다.

OCR은 P1~P6을 읽었지만 색상 주차칸 수가 맞지 않으면 같은 사진에서 주차칸만 어두운 영상 기준으로 한 번 재검출합니다. 기존 OCR 힌트와 유형·고유 ID가 각각 유일하게 대응해야 성공하며, 성공한 의미 지도에는 `parking_detection_profile: low_light_retry`를 기록합니다. 재검출 후에도 칸이 부족하거나 매핑이 모호하면 실패로 표시하고 직전 지도를 보존합니다.

Windows에서 결과 폴더를 교체할 때 `WinError 5/32/33`이 발생하면 짧게 기다려 최대 6회 시도합니다. 계속 실패하면 이전 결과를 복원합니다. 복원도 잠겨 실패하면 출력 폴더의 `.previous-<고유값>`에 이전 지도를 보존하고 오류에 위치를 표시합니다. 이 백업은 복원 확인 전 삭제하지 마세요. 새 지도 게시 후 백업 정리만 실패한 경우에는 성공 결과를 유지하고 서버에 정리 대기 경고를 남깁니다. `latest`의 PNG를 연 뷰어·탐색기 미리보기 등 폴더를 사용하는 프로그램과 OneDrive의 동기화 잠금을 확인하세요.

### 주차칸 외곽을 ParkingHaeven에 자동 적용

HTTP 서버에서 차량 박스와 점유 판정은 **차량 신뢰도 70% 이상**인 검출만 사용합니다. 예를 들어 P2 35%·P3 48% 검출은 표시·점유에서 제외하고 70%부터 포함합니다. 기존 모델의 추론·전후처리는 Worker에서 수행하고, 이전 추론이 끝나기 전에는 다음 프레임 추론을 시작하지 않습니다. ParkingHaeven 원본 파일과 모델은 수정하지 않으며 기존 ONNX Runtime Web 1.22.0을 사용합니다. Worker 초기화·추론 실패는 미확인으로 전달하고 경로 안내에 빈칸으로 사용하지 않습니다.

제어 중인 로버가 car로 검출되는 경우에는 같은 카메라·해상도이고 추론 영상 촬영 시각에서 150ms 이내인 유효한 ArUco 관측으로 본체를 구분합니다. 마커 네 모서리를 포함하는 차량 박스가 하나이며 크기·위치 조건이 맞을 때만 그 박스를 표시·점유에서 제외합니다. 같은 칸에 다른 차량 검출이 있으면 점유로 유지합니다. 마커가 없거나 오래됐거나 박스가 모호하면 제외하지 않습니다. 화면에 **ArUco로 로버 본체 제외** 또는 **로버/차량 구분 확인 필요**를 표시합니다. 이 점유 정보는 제어 중인 로버를 제외한 다른 차량 기준이며 `occupancy_scope`와 `rover_exclusion`에 적용 범위·근거를 기록합니다.

서버 재시작 후 웹에서 **Ctrl+F5 → 카메라 시작 → 빈 주차장 PNG 전송 · 맵 생성**을 실행합니다. 기본 OCR 모드에서 새 지도·경로 게시에 성공하면 색상 영역의 실제 외곽 꼭짓점을 P1~P6 구역으로 자동 적용하고 현재 영상의 설정을 저장합니다. 웹은 설정 모드로 전환됩니다. 표시된 경계가 실물 칸을 따르는지 확인하고 필요한 꼭짓점만 수동 수정한 뒤 **설정 저장**을 누르세요. ParkingHaeven 원본 파일을 바꾸지 않고 이 서버가 제공하는 연결 스크립트를 사용합니다.

꼭짓점은 동일 사진의 픽셀 좌표이며 웹 캔버스 크기에 맞춰 확대·축소합니다. cm 변환은 구역 설정에 사용하지 않습니다. 보통 네 꼭짓점이며, 네 점으로 외곽을 충분히 보존하지 못하면 추가 꼭짓점을 유지합니다. 촬영 후 영상 소스·카메라 세션·원본 해상도·종횡비가 바뀌거나 칸 ID·외곽 검증이 실패하면 기존 설정을 유지합니다. 카메라를 물리적으로 움직이거나 적용 이후 화면 캔버스 크기를 바꿨다면 다시 생성하세요. 물리적 카메라 이동의 자동 감지는 포함하지 않습니다.

고정 파일 `data/http_map_captures/latest/parking_regions.json`과 웹의 **주차칸 꼭짓점 JSON** 링크에서 원본 좌표와 지도 식별자를 확인할 수 있습니다. 이 파일은 서버 전달 규약입니다. 기존 웹 가져오기에 쓸 파일은 자동 적용 후 웹의 좌표 내보내기로 저장하세요. 초기 `occupied: null`, `occupancy_status: unknown`이며 자동 구역 생성만으로 빈칸이 확인되는 것은 아닙니다. 이후 웹의 기존 차량 검출 기능으로 점유를 확인하세요. 실시간 점유는 아래 픽셀 도착 테스트에 연결되며 cm 주행 경로·모터 제어 연결은 별도입니다.

서버 코드 변경 후에는 실행 중인 서버를 **Ctrl+C로 종료한 뒤 같은 명령으로 재실행**하고, 웹에서 **Ctrl+F5**를 누릅니다. 터미널에 `Generation: OCR (...)`, 웹에 새 사진의 OCR 안내가 표시되는지 확인하세요. 기본 OCR 모드에서는 지도 생성 후 아래 5개 픽셀 경로도 자동 생성합니다.

### 같은 HTTP 사진으로 cm 지도 만들기

전지 위 A~D와 독립 확인점 E를 실측해 [기준점 설정](assets/maps/parking_map_real_markers.json)에 입력하고 서버를 실행합니다. 설정의 `map_id`는 서버의 `--map-id`와 같아야 합니다.

```powershell
& $python -m scripts.http_map_server --web-root $webRoot --port 8001 --marker-layout assets/maps/parking_map_real_markers.json
```

웹에서 맵 생성 버튼을 누르면 같은 `source.png`와 이미 만든 픽셀 경로로 보정을 수행합니다. 화면에서 확인점 오차, cm 지도, 검증된 cm 경로를 확인할 수 있습니다. `latest/world/`에 자동 기준점과 보정 보고서를 저장합니다. E 없이 실행하면 cm 추정 미리보기를 제공하고, E 검증을 통과하면 주차칸 중앙까지 이어지는 `world/routes/*_cm.json`도 제공합니다. 검증에 실패한 회차는 픽셀 결과와 보정 오류를 표시합니다. cm 경로는 함께 생성한 `source.png`와 `labels.json`이 있는 캡처 폴더 구조로 보관하세요.

### 웹에서 카메라 좌표 등록과 맵 생성

위와 같이 `--marker-layout`을 지정한 서버를 실행하고 웹을 Ctrl+F5로 새로고침합니다. 지도 생성 패널의 **높이 보정용 카메라 좌표 (cm)**에 렌즈 X·Y·높이 Z와 마커 높이를 입력하세요. 마커 높이 기본값은 현재 로버의 실측값 12cm입니다. X·Y는 렌즈 바로 아래 점의 전지 좌표, Z는 전지 표면부터 렌즈까지 수직 높이입니다.

웹캠을 시작하고 로버를 치운 뒤 **현재 화면 PNG 전송 · 맵 생성**을 누릅니다. **cm 보정 검증 통과**와 **카메라 좌표 등록 완료**를 모두 확인하세요. 서버가 이번 캡처·카메라 세션·보정에 묶인 `world/camera_position.json`을 생성하므로, 이후 위치 표시는 숫자 입력 없이 실행합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m src.rover_control.pose_sender --preview-only
```

X·Y·Z를 모두 비우면 카메라 좌표 등록 없이 지도만 생성합니다. 일부 누락·유효하지 않은 숫자·마커 높이 이하의 Z는 거부합니다. cm 검증이 실패하면 좌표 미등록으로 표시하며 이전 캡처의 설정을 새 지도에 복사하지 않습니다. 입력란은 같은 페이지에서 유지되고, 새로고침하면 새 구도의 값을 다시 입력합니다. 웹의 ArUco 표시와 픽셀 도착 시험은 계속 픽셀 기준입니다.

### 웹에서 조건별 경로 확인

같은 캡처의 PNG·라벨·의미 지도로 다음 조건을 계산합니다. 웹의 **조건별 경로**에서 선택된 주차칸과 거리(px)를 확인하고 **PNG 보기 / PNG 저장 / waypoint JSON 저장**을 누릅니다.

| 조건 | 대상 주차칸 |
| --- | --- |
| A 건물 가까운 일반석 | 일반석 |
| 장애인석 지정 | 장애인석 |
| 출구 가까운 일반석 | 일반석 |
| B 건물 가까운 장애인석 | 장애인석 |
| 입구 가까운 장애인석 | 장애인석 |

파일은 `data/http_map_captures/latest/routes/`의 같은 10개 PNG·JSON에 덮어쓰며, 5개 모두 도로 영역·좌표 연결 검사를 통과한 뒤 게시합니다. 경로 검증이 실패하면 이번 의미 지도는 `last_failed/`에서 확인할 수 있고 직전 성공 `latest/`는 유지합니다. 웹에 **지도 생성 성공 / 경로 검증 실패**를 구분해 표시하며 일부만 생성된 경로는 게시하지 않습니다. API 응답의 `route_generation.status`는 `generated` 또는 `failed`이며, 성공 시 `cases`에 조건·선택 칸·거리·waypoint 수·고정 PNG/JSON URL을 제공합니다. `capture_id`는 기록 식별자이며 폴더명으로 사용하지 않습니다. 실제 위치는 `output_directory`, 저장 구분은 `storage_key`를 사용하세요.

이 경로는 **점유 미반영 정적 지도 시험**입니다. JSON의 `planning_mode`는 `static_map`, `occupancy_checked`는 `false`, 좌표는 원본 지도 픽셀입니다. 끝점은 주차칸에 연결된 도로 진입점(`waypoint_target: parking_road_node`)입니다. 실제 빈칸 선택과 주차칸 중앙 도착을 위한 점유·cm 보정·주행 검증은 후속 단계입니다.

### 1단계: 수신 PNG로 로컬 OCR 지도 생성 검사

웹 버튼이 OCR까지 자동 실행하므로 별도 검사 명령은 필수가 아닙니다. 실패한 회차를 로컬에서 다시 검사하려면 웹에 표시된 저장 폴더를 아래 `--capture-dir`에 넣습니다. 과거 힌트 매핑이 실패했더라도 `source.png`와 `report.json`이 저장됐다면 검사할 수 있습니다.

```powershell
& $python -m scripts.check_http_capture --capture-dir "data/http_map_captures/latest"
```

수신 보고서와 원본 PNG의 SHA-256·해상도를 대조한 뒤, 크기 변경이나 재인코딩 없이 같은 이미지로 기존 로컬 OCR 지도 생성을 실행합니다. 이름표 10개와 색상 시설 매핑을 모두 통과해야 성공입니다. 실제 영상에 주차장 전체와 A/B, P1~P6, EN/EX가 보이는지는 저장된 `source.png`와 OCR 미리보기로 확인하세요. 종이 바깥과 시설이 붙어 검출되면 **해당 PNG에서 확인한** 외곽 설정을 `--paper-preparation <파일>`로 지정할 수 있습니다.

결과는 해당 캡처 폴더의 `ocr_check_<고유값>/`에 저장합니다. `report.json`에 입력 정보·실패 단계·오류 또는 시설 10개 매핑 결과가 기록되고, 성공하면 `labels.json`, `map/graph.json`, `map/graph_preview.png`, `map/semantic.json`이 생성됩니다. OCR 상세 기록·미리보기는 `ocr/`에 남습니다. 수신 파일과 기본 지도, 이전 검사 결과는 덮어쓰지 않습니다.

## 로버 ArUco 위치·영상 방향각

같은 HTTP 서버를 재시작하고 웹을 Ctrl+F5로 새로고침한 뒤 카메라를 켭니다. 기존 웹캠을 공유하며 별도 OpenCV 카메라 창은 열지 않습니다. 기본 사전은 `DICT_4X4_50`, 로버 ID는 사용자 사진에서 확인한 **7**, 전방은 마커의 **오른쪽 축(+x)**입니다. 웹의 ArUco 모듈은 서버에서 제공하므로 ParkingHaeven 원본 파일을 수정할 필요가 없습니다.

```powershell
& $python -m scripts.http_map_server --port 8001 --rover-marker-id 7 --aruco-period-ms 100
```

웹 아래 패널에 마커 중심 `(x, y)` 픽셀과 영상 방향각을 표시합니다. 원점은 원본 카메라 영상 왼쪽 위, +x 오른쪽·+y 아래, 각도는 오른쪽 0°·시계 방향 양수입니다. 마커를 다시 붙여 전방이 바뀌면 `--marker-front-offset-deg`로 마커 오른쪽 축에서 전방까지의 보정각을 지정하세요. 로버 ID·사전은 `--rover-marker-id`, `--aruco-dictionary`로 지정합니다.

추천 기본 주기는 **100ms(10Hz)**입니다. 원본 해상도의 추적 프레임만 JPEG 품질 **0.92**로 전송하고, 지도 생성은 PNG를 유지합니다. 인코딩·전송·응답 시간을 포함해 다음 요청까지 남은 시간만 기다리며 요청은 중첩하지 않습니다. 새 비디오 프레임이 없으면 전송하지 않습니다. 인코딩만 200ms를 넘긴 프레임은 전송 전에 버립니다. 전송 요청 자체는 1초 제한으로 종료하지만 좌표 유효 시간은 계속 **200ms**입니다. 서버도 촬영 시각과 수신 시각을 모두 확인해 오래된 위치를 비웁니다.

JPEG 생성은 지원 브라우저에서 별도 Worker의 `OffscreenCanvas`로 처리합니다. 원본 프레임의 크기·품질·픽셀 좌표는 유지하며 영상 복사 시작 전부터 압축 완료까지의 시간도 촬영 나이에 포함합니다. Worker 미지원·실패 시 기존 UI 스레드 생성 방식으로 전환하고 패널에 명시합니다. Worker 응답이 늦거나 카메라가 변경되면 해당 프레임은 사용하지 않습니다. 캔버스 크기는 실제 해상도가 바뀔 때만 재설정합니다. 차량 YOLO 추론은 기존의 별도 Worker를 계속 사용합니다.

패널의 **최근 10초 요약**은 1초마다 갱신하며 각 구간의 평균/최댓값을 표시합니다. JPEG 생성 전체, 영상 복사, Worker 시작 대기·그리기·압축, 전송·응답, 서버 처리, cm 수학 변환, 변환 전 지도 검증, 파일 저장을 구별합니다. 유효 응답·만료 응답·전송 전 인코딩 만료 폐기·새 영상 대기 횟수와 브라우저 예약 실행 지연·주 스레드 긴 작업도 함께 봅니다. 압축 콜백까지의 대기 시간이 포함되므로 JPEG 생성 시간이 모두 압축 연산 시간이라는 뜻은 아닙니다. 미검출 등으로 cm 변환을 실행하지 않은 관측은 0ms가 아닌 **미측정**으로 표시합니다.

`POST /api/aruco`에 진단용 `server_timing_ms`(본문 수신·디코딩·추적·추적 파일 저장·도착 처리·전체)와 `arrival_test.timing_ms`(수학 변환·변환 전 지도 검증·도착 파일 저장·전체)를 추가했습니다. 서버 전체는 요청 처리 시작부터 응답 작성 전까지이며 네트워크 왕복이나 브라우저의 응답 처리 대기는 포함하지 않습니다. `GET /api/aruco-debug`에서도 마지막 입력의 `server_timing_ms`, `tracking_timing_ms`, `arrival_timing_ms`를 확인합니다. 도착 상태의 시간은 마지막 관측 처리에 대한 진단이며 GET 조회 시 새 관측으로 갱신하지 않습니다. 기존 위치·좌표·만료 계약은 유지합니다.

CLI 서버는 추적·도착 진단 JSON을 각각 별도 스레드에서 기록합니다. 실시간 위치와 도착 상태는 메모리의 API 결과를 사용하고, 파일 교체·잠금 재시도가 HTTP 응답이나 위치 조회를 기다리게 하지 않습니다. 각 기록기는 기록 중인 스냅샷 외에 **최신 대기 상태 한 개**만 보관하며 밀린 중간 기록은 생략합니다. 한 관측 처리 중의 여러 저장 요청은 최종 상태로 모으고, 같은 만료 상태의 반복 GET은 경과 시간만 갱신하고 다시 저장하지 않습니다. ArUco 검출과 현재 관측 조회의 잠금도 분리해 긴 검출 중에 기존 좌표의 200ms 만료를 확인할 수 있습니다. 검출 결과·cm 보정·안전정지 기준은 바꾸지 않습니다.

응답의 선택 필드 `persistence`와 `arrival_test.persistence`에는 `mode: async_latest`, 대기·기록 여부, 등록/완료 버전, 생략된 중간 기록 수, 마지막 실제 기록 시간(`last_write_ms`), 마지막 오류(`last_error`)를 표시합니다. 저장 오류는 `persistence_warning`과 로그에도 표시하고 기존 파일을 보존합니다. 패널의 **파일 저장·등록(응답 경로)**은 요청이 실제 기다린 시간이며, **별도 기록 최근 소요**는 백그라운드 파일 기록의 마지막 완료 시간입니다. 후자는 현재 프레임의 처리 시간이나 10초 평균이 아닙니다. 파일은 API보다 늦을 수 있고 관측 시각은 기록 완료 시각으로 바꾸지 않으므로, 파일을 직접 읽는 소비자도 원래 촬영·수신 시각으로 만료를 확인해야 합니다. 주행기는 기존 HTTP API를 계속 사용합니다. 프로그램에서 `handler_for()`를 직접 사용하는 경우에는 호환성을 위해 동기 기록이 기본이며, `async_diagnostics=True`로 선택하고 종료 시 반환된 핸들러의 `close_diagnostics()`를 호출합니다.

적용하려면 HTTP 서버를 현재 코드로 재시작한 뒤 웹을 Ctrl+F5로 새로 여세요. 카메라를 시작하고 기존 실측값을 확인한 뒤 로버를 치운 상태에서 맵을 다시 생성합니다. 이후 감시 모드와 도착 테스트를 켜고 진단 요약을 확인하세요. 브라우저 설정과 부하에 따른 실제 개선 폭은 적용 후 측정해야 합니다.

일반 검출이 실패하면 최근 유효 위치 주변을 **원본 2배 확대(`roi_2x`) → 대비 보정 2배 확대 → 전체 대비 보정** 순서로 다시 읽습니다. 실제 이동 누락 영상에서 대비 보정 없이 확대할 때만 복구되는 사례를 확인했습니다. 이전 위치는 검색 영역에만 사용하며 **현재 영상에서 ID를 다시 읽어야** 검출로 인정합니다. 패널에 최근 20프레임의 ID 검출률과 검출 방법을 표시하고 카메라 세션·해상도가 바뀌면 검출률 이력을 초기화합니다. 심한 흔들림·가림으로 실제 무늬를 읽지 못한 프레임에는 현재 좌표를 만들지 않습니다.

웹의 **마커 누락 원본 영상 확인** 링크는 최근 미검출 입력 한 장을 보여줍니다. `GET /api/aruco-debug?miss=1`은 그 프레임의 촬영 시각·검출 단계·시간·해시와 고정된 프레임 URL을 반환합니다. `?miss=1`을 빼면 최근 입력을 확인합니다. 최근 입력/누락 각 한 장과 진단 조회용 한 장만 메모리에 보관하며 이미지 파일은 누적하지 않습니다. 진단 영상은 현재 카메라에서 실제로 수신한 이미지이며 지도 사진이 아닙니다.

ArUco 패널은 JPEG 인코딩, 전송·응답, 서버 검출 시간을 따로 표시합니다. `서버 검출 detected · 유효성 stale`은 마커는 읽었지만 프레임이 늦었다는 뜻이고, `서버 검출 lost`는 ID 7 마커를 찾지 못했다는 뜻입니다. `signal timed out`에 해당하는 경우에는 전송·응답 시간 초과를 표시합니다. 재시작·Ctrl+F5 후 로버 상단 마커가 보이도록 놓고 웹 탭을 전면에 둔 상태에서 응답 간격을 확인하세요. 브라우저 비활성 탭 제한·기기 부하 때문에 10Hz를 보장하지 않습니다. 2026-11-18 실제 정지/이동 포함 구간에서 서버 수신 간격 중앙값 약 103~104ms를 확인했지만, 이동 구간 최대 365~400ms 공백과 별도의 실제 검출 누락도 남았습니다. [확인 범위와 미해결 사항](docs/ROADMAP.md)

정지/이동 구간을 따로 수집할 때는 아래 명령을 사용합니다. 실행 후 해당 동작을 수행하세요. 고유 프레임의 ID 검출률과 GET 조회 중 위치 만료를 구분하고, 서버 수신 간격·처리 시간·촬영 나이·마커 이동 범위를 기록합니다. 서버 수신 간격은 브라우저 응답 간격과 다르며, GET에서 잰 촬영 나이는 폴링 대기 시간을 포함합니다. `data/rover_runs/aruco/diagnostics/`의 라벨별 JSON과 해당 구간의 마지막 누락 원본만 갱신합니다. 앞선 기록을 보존하려면 다른 `--output-dir`을 지정하세요.

```powershell
& $python -X utf8 -m scripts.diagnose_aruco_tracking --label stationary --duration 10
& $python -X utf8 -m scripts.diagnose_aruco_tracking --label moving --duration 60
```

진단 JSON의 `detection_attempt_details`에는 실제 실행한 검출별 소요 시간·읽은 ID·거부 후보 수가 들어갑니다. `fallback_budget_exhausted`는 약 100ms 보완 검출 예산 때문에 일부 재시도를 생략했는지 나타냅니다. 새 필드가 없다면 8001 포트의 서버 프로세스를 확인하고 현재 코드로 재시작하세요.

```powershell
Invoke-RestMethod http://localhost:8001/api/rover-pose | ConvertTo-Json -Depth 6
```

`POST /api/aruco`가 검출하고 `GET /api/rover-pose`가 최신 상태를 반환합니다. `rover.center_px`, `rover.heading_deg`, `tracking_status`를 확인하세요. `detected`일 때만 현재 로버 값이 있으며 `lost`·`ambiguous`·`stale`에는 `rover: null`입니다. 촬영 시각과 서버 수신 시각 중 먼저 200ms를 넘기는 기준으로 GET에서 만료 처리하며, 도착 상태 조회의 현재 좌표·안내도 촬영 후 남은 유효 시간만 사용합니다. JSON은 고정 파일 `data/rover_runs/aruco/latest.json`에 덮어씁니다. 파일을 직접 읽는 소비자는 `client_captured_at`과 같은 노트북의 `time.monotonic()`, `received_monotonic_s`, `valid_for_ms`로 만료 여부를 직접 확인해야 합니다.

이 API의 결과는 `coordinate_frame: camera_image`, `unit: pixel`인 로버 상단 마커 중심·영상 방향각입니다. 월드 cm 변환과 주행 입력 전송은 아래 `pose_sender` 명령으로 실행합니다. 마커 모서리 순서는 [OpenCV 문서](https://docs.opencv.org/4.x/d5/dae/tutorial_aruco_detection.html)를 따릅니다.

### 보정된 cm 위치를 주행 프로그램에 보내기

같은 노트북에서 서버를 실행합니다. 주행 시작 전에 카메라 위치를 정하고, 로버를 치운 상태에서 지도 생성 버튼을 눌러 확인점 검증을 통과한 `latest/world/map_calibration.json`과 cm 경로를 준비합니다. 이때 A~D 십자의 픽셀과 실측 cm 좌표로 구한 변환식을 저장합니다. 주행 중에는 같은 카메라 구도에서 저장한 변환식을 계속 사용하므로 십자가 가려져도 로버 위치를 변환할 수 있습니다. 카메라 위치·방향·줌이나 전지 배치를 바꾼 다음에는 주행 전에 다시 보정합니다.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -X utf8 -m scripts.http_map_server --port 8001 --marker-layout assets/maps/parking_map_real_markers.json
```

높이 보정에는 현재 카메라 렌즈 중심의 월드 좌표 `[X, Y, Z]cm`를 실측해 입력합니다. 카메라 내부 보정 파일 대신 이 실측 위치와 기존 바닥 보정식을 사용합니다. 측정 기준은 다음과 같습니다.

| 입력 | 측정 방법 |
| --- | --- |
| 카메라 X·Y | 렌즈 중심에서 전지 평면으로 수직으로 내린 점의 좌표. 전지 왼쪽 위가 원점, 오른쪽 +X·아래쪽 +Y입니다. 영상 중앙이 바라보는 점과 다릅니다. 전지 밖도 가능하며 왼쪽·위쪽은 음수입니다. |
| 카메라 Z | 전지 표면에서 렌즈 중심까지의 수직 높이. 렌즈에서 전지까지의 비스듬한 거리가 아닙니다. 마커 높이보다 커야 합니다. |
| 마커 높이 | 전지 표면에서 로버 상단 마커 면 중심까지의 수직 높이. 현재 실측 기본값 12cm입니다. |
| 중심 오프셋 | 마커 중심에서 구동 바퀴 축 중간점까지 로버 전방·오른쪽 거리. 현재 기본값은 `[0, 0]cm`입니다. |

추나 수직 기준을 사용해 렌즈 바로 아래 점을 찾고 X·Y를 재세요. 카메라 배치가 바뀌면 X·Y·Z를 다시 측정하고 현재 구도로 지도를 다시 생성합니다. 카메라 각도나 마커 한 변 길이는 이 방식의 입력값이 아닙니다. 마커는 전지와 평행하게 고정하고 마커의 +x가 로버 전방을 향하는지 확인하세요.

렌즈 실측값은 [웹에서 맵 생성과 함께 등록](#웹에서-카메라-좌표-등록과-맵-생성)하거나 아래 CLI로 입력합니다. 카메라 구도가 바뀌면 렌즈 위치를 다시 측정합니다. `data/http_map_captures/latest/world/camera_position.json`에 현재 캡처·카메라 세션·보정 해시와 함께 저장합니다. 같은 지도에서는 아래 명령만으로 높이 보정된 위치를 확인합니다. 이 파일은 로컬 실행 설정이며 Git 추적 대상이 아닙니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m src.rover_control.pose_sender --preview-only
```

새 지도·보정으로 바뀌면 저장값을 거부합니다. 아래처럼 실측값을 명시하면 현재 캡처에 묶어 설정을 다시 저장합니다. 카메라가 물리적으로 이동한 것은 자동 검출하지 못하므로 이동 후에는 반드시 재측정·재보정하세요.

`world/map_calibration.json`이 없으면 위치 표시기는 캡처 보고서의 cm 보정 실패 원인을 표시합니다. 픽셀 지도·경로 생성 성공만으로 cm 보정 성공을 뜻하지 않습니다. 전지 외곽은 실제 종이 경계를 검출한 값이 아니라 십자 실측값에서 계산한 값입니다. 작은 외삽 오차는 영상 가로·세로 각각 2% 여백까지 허용하고 보정 보고서의 `paper_bounds`에 원래 계산 좌표·허용 여백·이탈 여부를 기록합니다. 좌표를 강제로 잘라 맞추지 않으며 독립 확인점 E의 1cm 검증도 유지합니다. 여백을 넘으면 촬영 범위와 A~D 실측값·전지 크기를 함께 확인하세요. 웹의 cm 보정 검증 통과 후 위치 표시를 실행하며, 카메라·전지를 이동했다면 렌즈 X·Y·Z도 재측정합니다.

새 PowerShell에서 저장소 루트로 이동한 뒤 아래를 실행하고 실측값을 입력합니다. 기존 웹캠 API를 사용하므로 카메라를 추가로 열지 않습니다. 터미널에는 약 1초마다 cm 위치와 월드 방향각이 표시됩니다.

```powershell
$cx = [double](Read-Host '렌즈 바로 아래 점의 X 좌표(cm)')
$cy = [double](Read-Host '렌즈 바로 아래 점의 Y 좌표(cm)')
$cz = [double](Read-Host '전지 표면부터 렌즈까지 수직 높이(cm)')
.\.venv\Scripts\python.exe -X utf8 -m src.rover_control.pose_sender --preview-only --camera-position-cm $cx $cy $cz --marker-height-cm 12 --center-offset-cm 0 0
```

시작 메시지의 `높이 보정 적용`, 카메라 좌표와 마커 높이를 확인합니다. 코드가 실측값을 추정하거나 기존 한 점의 오차를 상수로 더하지 않습니다. 저장된 값과 명시적 카메라 입력이 모두 없으면 실행을 중단합니다. 높이 미보정 진단은 명시적으로 선택해야 하며 `--preview-only`에서만 허용합니다. 바닥에 놓은 마커 자체의 좌표를 확인할 때는 중심 오프셋도 0으로 둡니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m src.rover_control.pose_sender --preview-only --floor-projection-only --center-offset-cm 0 0
```

높이 보정은 렌즈 위치 C와 바닥 투영점 Q 사이의 광선에서 마커 높이 h의 교점을 계산합니다. XY 계산은 `C_xy + (1 - h / C_z) × (Q_xy - C_xy)`이며 그 뒤 바퀴 축 오프셋을 적용합니다. 지도·경로는 기존 바닥 cm 좌표를 유지합니다. 마커 중심과 전방 두 점에 동일 높이 보정을 적용하므로 전지와 평행한 마커의 방향각을 보존하며, 기존 16.4° 같은 방향 오차를 임의로 없애지는 않습니다. 마커의 기울기·부착 방향, 렌즈 왜곡과 실측 오차는 별도로 검증해야 합니다. 원점은 전지 왼쪽 위, +x 오른쪽·+y 아래, 오른쪽 0°·시계 방향 양수입니다. P5 교점 또는 독립 십자 E의 검증은 초기 지도·경로 생성 때 수행합니다.

위치를 주행기에 전달하려면 위 명령에서 `--preview-only`를 빼고 실행합니다. 목표 주기는 0.10초이고 UDP `127.0.0.1:8766`으로 `pose`를 전송합니다. `captured_monotonic_s`는 원래 서버 수신 시각을 유지합니다. 같은 프레임을 반복 조회해 관측 시각을 새로 만들지 않습니다. 로버 마커 미검출·중복, 200ms 만료, 통신 오류, 카메라 세션·원본 해상도·기준 지도 불일치에는 `lost`를 보냅니다. 새 기준 지도를 생성하면 새 경로와 위치 전송기를 다시 실행합니다. 실패 뒤 주행기는 정지 상태로 종료하므로 문제를 해결하고 다시 실행합니다.

좌우 PWM과 정지 시험을 마친 뒤, 별도 PowerShell에서 같은 캡처의 주행용 경로를 지정합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m src.rover_control.drive --usb --route data/http_map_captures/latest/world/routes/01_building_a_cm.json --max-speed-cm-s 4
```

ADB가 PATH에 없으면 `--adb '<adb.exe 경로>'`를 추가합니다. 위치·주행 명령의 세부 규약은 [팀 가이드](docs/TEAM_GUIDE.md#경로와-로버-위치)에 있습니다.

### 실제 주행 경로 선택

`drive --route`에 같은 캡처의 `world/routes/`에 있는 cm 경로 JSON을 지정합니다. `01_building_a_cm.json`은 A 건물 가까운 일반석, `02_accessible_cm.json`은 장애인석, `03_exit_cm.json`은 출구 가까운 일반석, `04_building_b_accessible_cm.json`은 B 건물 가까운 장애인석, `05_entrance_accessible_cm.json`은 입구 가까운 장애인석입니다. 선택된 주차칸 중앙이 최종 목적지입니다. 주행기는 시작할 때 지정한 파일을 읽으며, 웹의 실시간 `route_revision`이나 점유 상태를 받아 경로를 교체하는 연결은 아직 없습니다. 웹의 픽셀 도착 시험 드롭다운은 수동 이동 시험에 사용합니다.

실제 주행기는 남은 경로 길이와 목표까지의 직선거리가 모두 2cm 이내이면 정지 명령을 보내고, 정지 응답 뒤 새 위치 3개가 목표 2cm 이내에서 서로 0.5cm 이내로 유지되는지 확인합니다. 아래 웹의 픽셀 도착 성공은 이 정지 확인과 별도입니다.

ArUco 보완 검출이 반환하는 모서리도 원본 카메라 픽셀 기준이므로 같은 높이 보정과 중심 오프셋 0cm를 적용합니다. 웹 도착 시험의 두 시점 위치 비교는 기본 최대 5초 동안 기준점을 보관합니다. 실제 위치 전송기와 주행기의 200ms 관측 만료·정지는 유지하며 회색 마지막 위치를 주행 입력으로 사용하지 않습니다. 재검출이 성공해도 촬영 시각이 오래되면 주행기는 중단됩니다.

## 픽셀 도착 판정 테스트

현재 캡처의 `world/camera_position.json`이 있으면 기존 `CapturePose`의 cm·마커 높이 보정을 재사용하고, 보정된 월드 위치를 같은 지도의 픽셀로 역투영합니다. **파란 점 표시와 도착 판정·현재 위치 경로 갱신은 모두 이 바닥 기준 위치를 사용합니다.** 상태의 **높이 보정 적용**을 확인하세요. 상단 마커의 영상 중심과 점이 떨어져 보이는 것이 정상입니다. 별도 `pose_sender` 실행은 필요 없습니다. 목표 원·허용 거리·안정성 기준은 기존 지도 픽셀을 유지합니다.

실측값이 없으면 기존 영상 좌표 시험을 유지하고 **높이 보정 미적용**을 표시합니다. 보정 파일이나 저장값이 잘못됐으면 원본 좌표로 대체하지 않고 시작을 거부합니다. 시험 도중 지도 보정·카메라 실측값이 바뀌면 무효화하고 다시 시작해야 합니다. 서버 재시작 후 웹을 Ctrl+F5로 새로 열었다면 카메라 세션이 바뀌므로 실측값을 입력하고 지도를 다시 생성하세요. 같은 구도라면 실측값은 재사용할 수 있습니다.

서버 재시작·웹 Ctrl+F5 후 카메라를 켜고, 로버를 치운 상태에서 **맵을 1회 생성**합니다. 이번 기능은 카메라 연결 정보가 함께 저장돼야 하므로 업데이트 전의 지도는 한 번 다시 생성해야 합니다. 이후에는 지도 재생성 없이 마커 추적과 케이스 변경만 수행합니다.

1. 자동 지정된 칸 경계를 확인한 뒤 웹 상단 **모드 선택 → 감시 모드**를 누릅니다. 앞서 “AI 모니터링”이라고 안내했던 차량 검출 모드의 실제 버튼명입니다. 기존 차량 검출 결과를 사용하며, 빈칸은 최소 3개의 새 관측이 2초 이상에 걸쳐 확인돼야 선택할 수 있습니다. 점유 중인 칸은 즉시 후보에서 제외합니다.
2. **로버 도착 판정 테스트**에서 5개 조건 중 하나를 선택합니다. 기본은 조건에 맞는 빈칸 자동 선택입니다. 옆 목록에서 P1~P6을 직접 지정할 수도 있습니다. 일반 조건에는 일반석만, 장애인 조건에는 장애인석만 허용합니다. 점유 칸을 지정하면 **이미 점유된 주차칸입니다**를 표시하고 시작을 막습니다. 미확인 칸이나 최신 점유가 없는 상태도 시작할 수 없습니다.
3. **도착 영역(칸 면적 %)**을 지정하고 **테스트 시작**을 누릅니다. 기본 50%, 조정 범위 10~75%입니다. 노란 원의 중심은 **주차칸 외곽의 중심**이며 원 면적이 지정한 비율이 되도록 칸마다 반지름을 자동 계산합니다. 원이 칸을 벗어나지 않도록 필요한 경우 크기를 제한합니다. 유효한 마커 관측이 들어오면 현재 로버 위치에서 도로를 따라 칸 입구까지 연결하고, 중앙까지 직선 예시 구간을 표시합니다. 하늘색 점은 판정용 마커 위치입니다.
4. 로버를 수동으로 이동합니다. **주차칸 중앙의 노란 원 안**에서 첫 유효 위치를 기준점으로 저장하고, **촬영 시각이 최소 2초 뒤인 새 관측**이 같은 원 안에서 기준점으로부터 `min(5px, 자동 반경/3)` 이내이면 **성공 — 도착 판정 완료**가 표시됩니다. 중간 연속 인식이나 최소 5관측은 요구하지 않으며 두 개의 새 유효 관측으로 비교할 수 있습니다. 높이 보정 적용 시 마커 아래 바닥 위치이며, 미적용 시 상단 마커의 영상 중심입니다. 중간에 이동이나 원 이탈이 관측되면 기준점을 다시 잡습니다. 입구에 머무르는 것으로는 중앙 도착이 완료되지 않습니다.
5. **더 적합한 빈칸으로 자동 변경**은 기본으로 켜져 있습니다. 예를 들어 출구 조건에서 P4가 점유돼 P5로 이동하다 P4가 2초 연속 빈칸으로 확인되면 현재 위치부터 P4로 다시 경로를 계산합니다. 목표 변경 시 도착 유지 시간은 초기화합니다. 직접 지정한 칸은 자동 변경하지 않습니다. 자동 변경을 끄면 처음 선택된 칸을 유지합니다. 도착 원 진입 전 현재 목표가 점유되면 자동 조건은 대체 빈칸을 찾고, 직접 지정/자동 변경 해제 상태 또는 대체 빈칸이 없으면 안내를 중단합니다. **원에 진입하면 현재 목표를 고정**합니다. 이후 다른 차량의 점유나 미확인이 발생하면 다른 칸으로 바꾸거나 성공 처리하지 않고 안내·안정 유지 시간을 중단합니다. 확인된 로버 본체만 점유에서 제외하고 실제 다른 차량은 계속 반영합니다. 목표 고정은 테스트를 새로 시작할 때 해제됩니다.
6. 케이스·직접 지정 칸을 바꾸면 기존 시험을 중단합니다. 자동 변경 옵션은 중단 후 바꿀 수 있습니다. 목표가 아직 빈칸이고 도착 반경의 두 배 이내에 접근했다면 더 좋은 칸으로 변경하지 않습니다. 반복 변경은 최소 2초 간격으로 제한하며, 현재 목표가 점유되면 이 제한을 적용하지 않습니다. 성공 이후에는 목적지를 변경하지 않습니다.

마커 미검출이나 현재 좌표의 200ms 만료만으로 비교 기준점을 초기화하지 않습니다. 현재 좌표·안내는 비우고 최근 위치는 회색 참고점으로만 표시하며, 새 유효 관측이 들어와야 성공할 수 있습니다. 기준점은 기본 최대 5초 보관하고 만료되면 다시 잡습니다. 이 방식은 두 시점의 정지 위치를 비교하며 미검출 사이의 움직임까지 증명하지는 않습니다. 같은 프레임·중복 또는 역순 촬영 시각은 비교를 진행시키지 않습니다. 중복/다른 ID, 확인된 이동·원 이탈, 목표 점유/미확인, 지도·카메라·보정 변경은 비교를 초기화하거나 시험을 무효화합니다. 구도·줌·크롭은 유지하세요.

「현재 마커 관측 대기 중」은 실제 ID 미검출뿐 아니라 오래된 좌표 때문에도 나타납니다. 정지한 채 오래 기다려야 한다면 ArUco의 `detection_status`/`tracking_status`와 도착 패널의 **도착 확인 재시작 횟수·마지막 사유**를 함께 확인하세요. API의 `hold_reset_counts`, `last_hold_reset`은 관측 공백·누적 누락·위치 흔들림·ID 모호함·점유 차단 등을 구분하고 성공 후에도 보존합니다. 새 시험을 시작하면 비웁니다. 화면에서 무늬가 보인다는 사실만으로 매 프레임의 ID 판독이나 좌표 유효성을 보장하지 않습니다.

`GET /api/arrival-tests`에서 현재 빈칸 기준 케이스·칸 상태를 조회하고, `POST /api/arrival-test/start`에 `{case_id, capture_id, arrival_area_ratio:0.5, hold_seconds:2.0, parking_space_id:null, auto_retarget:true}`로 시작합니다. 중단은 `POST /api/arrival-test/stop`, 상태는 `GET /api/arrival-test`입니다. 웹은 상태를 약 250ms마다, 후보 목록은 1초마다 표시하며 ArUco 입력은 기존 목표 100ms 주기를 사용합니다. 상태의 `goal_px`는 칸 중앙, `road_goal_px`는 도로 진입점, `arrival_region`은 화면·판정이 공유하는 원 정보입니다. `radius_px`는 자동 계산한 반지름입니다. `waypoints`, `route_revision`, `target_changes`, `guidance_available`이 현재 안내 결과이며 고정 JSON `data/rover_runs/arrival/latest.json`에 덮어씁니다. `coordinate_frame: map_image`, `unit: pixel`, `planning_mode: image_pixel_test`입니다. 도착 비교 방식은 `arrival_method: two_observation_comparison`이며, 기존 `hold_seconds`는 최소 촬영 간격(기본 2초), `held_seconds`는 기준점과 마지막 새 유효 관측 사이의 촬영 간격입니다. `comparison_anchor_px`, `comparison_displacement_px`, `comparison_max_age_seconds`로 기준점·이동량·보관 한도를 제공합니다. 누락 시간 누적 판정은 제거했고 호환용 `hold_pause_seconds`는 0입니다. 마지막 `parking_approach_px`는 중앙까지의 직선 미리보기로 주차 기동·충돌 회피를 보장하지 않습니다.

기존 모델 추론 결과만 사용해 `POST /api/parking-occupancy`로 **새 추론이 끝날 때마다** 전송합니다. 동일 상태도 생략하지 않으며 추가 추론이나 과거 관측의 시각 갱신은 없습니다. `GET /api/parking-occupancy`로 현재 상태를 조회하고 고정 파일 `data/rover_runs/occupancy/latest.json`에 최신 관측을 저장합니다. TTL은 공통 점유 기준인 **촬영 후 5초**입니다(ArUco 위치의 200ms 기준은 유지). 추론 실패·미관측·점유 만료는 `unknown`으로 처리하고 안내·도착 유지 시간을 중단합니다. 연속 빈칸 확인은 촬영 시각끼리 비교하고, 새 프레임 없이 기다린 시간으로 완료하지 않습니다. 같은 빈칸 후보·시작점의 경로 계산은 캐시를 재사용합니다. 페이지를 새로 열거나 카메라를 다시 연결하면 지도를 새로 한 번 생성하세요. 상단의 기존 5개 PNG/JSON은 계속 점유 미반영 정적 예시이며 실시간 안내는 도착 테스트 패널에서 확인합니다.

도착 테스트의 조건 목록은 고정된 이름을 사용하고, 목표 칸·빈칸 상태는 아래 상태 영역에 표시합니다. 갱신마다 목록을 새로 만들지 않아 선택한 조건과 수동 지정 칸을 유지합니다. 칸 목록을 조작하는 동안에는 표시 글자 변경도 보류하고, 최신 점유에 따른 시작 차단은 계속 적용합니다. 상태 줄에는 관측 나이와 5초 만료 기준을 표시합니다.

이 시험은 보정 적용 여부에 따른 로버 기준점의 도착을 표시합니다. 남아 있는 cm 실측 오차를 없애지는 않으며, 실제 모터 주차 완료와 차체 외곽 검증은 별도입니다.

## 대체된 작업 방식

| 이전 | 현재 |
| --- | --- |
| ~~`parking_map_v1.png`를 기본 지도로 사용~~ | `parking_map_real.png`와 OCR 라벨을 사용 |
| ~~새 사진마다 시설별 픽셀 힌트를 손으로 입력~~ | `scripts.generate_map`으로 자동 생성. 픽셀 `hint`와 실측 `hint_cm`은 필요한 경우 직접 지정 가능 |
| ~~숫자 `1~6`만 인쇄해 OCR로 읽기~~ | `P1~P6`으로 표기 |
| ~~이전 카메라 구역과 점유 파일 재사용~~ | 새 구도의 카메라 영역을 다시 지정. 이전 기록은 `archives/`에 보관 |

점유 인식 설정은 [카메라 점유 설정](docs/TEAM_GUIDE.md#카메라-점유-설정)을 참고하세요. 테스트 명령은 `& $python -m unittest discover -s tests -v`입니다. 남은 팀별 작업은 [로드맵](docs/ROADMAP.md), 이전 구현과 실행 로그는 [인수인계 기록](docs/PROJECT_HANDOFF.md)에 있습니다.

</details>
