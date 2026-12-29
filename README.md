# AI Valet Parking Rover

천장 카메라로 모형 주차장의 도로와 빈자리를 파악하고, 사용자가 선택한 조건에 맞는 주차칸까지 Arduino UNO Q 로버를 주행시키는 프로젝트입니다.

[App Lab 앱 다운로드](https://github.com/isthisit123/ai-valet-parking-rover/releases) · [상세 실행 가이드](docs/RUN_GUIDE.md)

## 주요 기능

- **지도·점유 인식** — 카메라로 주차칸과 진입 경로를 만들고 빈칸 상태를 갱신합니다.
- **자연어 주차 조건** — 주차칸 유형, 제외할 칸, 시설과의 거리, 후보 순위를 해석합니다.
- **자율 주차** — ArUco로 로버의 위치와 방향을 추적해 목표 칸까지 주행합니다. ToF를 장착한 로버는 전방 장애물이 나타나면 제동하고, 거리와 위치를 다시 확인한 뒤 주행을 재개합니다.

## 실행 방법

Windows PowerShell 기준입니다. PC와 UNO Q를 같은 네트워크에 연결하고 저장소 루트에서 실행합니다.

### 1. PC 환경 준비

```powershell
git clone https://github.com/isthisit123/ai-valet-parking-rover.git
cd ai-valet-parking-rover
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

웹에서 새 지도를 생성하려면 OCR 환경도 설치합니다.

```powershell
py -m venv .venv-ocr
.\.venv-ocr\Scripts\python.exe -m pip install -r requirements-ocr.txt
```

자연어 기능을 사용하려면 저장소 루트의 `.env`에 `MINDLOGIC_API_KEY`를 설정합니다. 웹에서 주차칸을 직접 선택할 수도 있습니다.

### 2. UNO Q 앱 실행

전방 VL53L0X를 장착한 로버는 Releases에서 **Q-ROVER Encoder Receiver ToF Recovery v2.zip**을 받아 App Lab에서 **Import → Run** 순서로 실행합니다. 저장소에도 [ToF 수신 앱 ZIP](apps/qrover_encoder/q_rover_encoder_receiver_tof_resume.zip)이 있습니다. ToF 센서가 없는 로버에는 [기본 수신 앱 ZIP](apps/qrover_encoder/q_rover_encoder_receiver.zip)을 사용합니다.

### 3. 웹 서버와 카메라

첫 번째 PowerShell에서 웹캠 번호, ArUco 마커 ID, 마커 오른쪽 축에서 로버 전방까지의 시계 방향 각도를 입력합니다. 아래 기준점 설정 파일은 저장소에 포함된 예제 주차장용입니다. 다른 배치에서는 기준점을 실측한 설정 파일을 지정합니다. [기준점 보정 안내](docs/RUN_GUIDE.md#카메라에서-빨간-십자-자동-검출)

```powershell
$cameraIndex = Read-Host '웹캠 번호'
$markerId = Read-Host '로버 ArUco 마커 ID'
$frontOffset = Read-Host '로버 전방 보정각(도, 시계 방향 +)'
$markerLayout = 'assets/maps/parking_map_real_markers.json'

.\.venv\Scripts\python.exe -B -X utf8 -m scripts.http_map_server --port 8001 --camera-index $cameraIndex --marker-layout $markerLayout --rover-marker-id $markerId --marker-front-offset-deg $frontOffset
```

시연 장비는 웹캠 **1번**, `DICT_4X4_50` 마커 **ID 6**, 전방 보정 **90°**를 사용했습니다.

[웹 화면](http://localhost:8001)에서 카메라를 켭니다. 빈 주차장으로 지도를 만들고 실측 렌즈 좌표와 마커 높이를 등록해 cm 보정을 확인합니다. 감시 모드를 켠 뒤 웹에서 주차칸을 직접 고르거나 자연어 조건을 해석·적용하고 **테스트 시작**을 누릅니다. [지도 생성·카메라 실측 상세 절차](docs/RUN_GUIDE.md#웹에서-카메라-좌표-등록과-맵-생성)

### 4. 로버 주행

두 번째 PowerShell에서 UNO Q의 현재 IP와 좌우 바퀴 중심 사이의 실측 거리(cm)를 입력하고 사전 검사를 실행합니다.

```powershell
$roverHost = Read-Host 'UNO Q IP 주소'
$trackWidthCm = Read-Host '좌우 바퀴 중심 사이 거리(cm)'

.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\web_drive.py --rover-host $roverHost --track-width-cm $trackWidthCm --encoder-drive
```

사전 검사에서 목적지와 경로를 확인한 뒤 같은 창에서 실주행을 시작합니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 .\apps\qrover_encoder\web_drive.py --rover-host $roverHost --track-width-cm $trackWidthCm --encoder-drive --drive
```

정지는 웹의 **테스트 중단** 또는 주행 터미널의 **Ctrl+C**를 사용합니다.

## 관련 문서

- [App Lab 수신 앱·배선](apps/qrover_encoder/README_KO.md)
- [상세 실행·보정·개발자 검증](docs/RUN_GUIDE.md)
- [시스템 설계와 기술 설명](docs/PRESENTATION_TECHNOLOGY.md)
- [팀 통합 가이드](docs/TEAM_GUIDE.md) · [검증 기록](docs/ROADMAP.md)

## 시연 영상

1. [주차장 지도 생성](https://youtu.be/q-w5XM8kyVM)
2. [로버 자율 주차 시연](https://youtu.be/3VzuHtHgJnM)
