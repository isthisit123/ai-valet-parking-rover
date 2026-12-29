"""편집한 UNO Q 앱 소스 네 파일을 App Lab 가져오기 ZIP으로 다시 묶는다."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
APP_NAME = 'q_rover_encoder_receiver'
TOF_APP_NAME = 'q_rover_encoder_receiver_tof_resume'
FILES = ('app.yaml', 'python/main.py', 'sketch/sketch.ino', 'sketch/sketch.yaml')


def package(root=ROOT, *, tof=False):
    root = Path(root)
    sources = {name: (root / APP_NAME / name).read_bytes() for name in FILES}
    app_name = TOF_APP_NAME if tof else APP_NAME
    if tof:
        sketch = sources['sketch/sketch.ino']
        flag = b'#define ROVER_TOF_ENABLED 0'
        if sketch.count(flag) != 1:
            raise ValueError('기본 ToF 옵션을 한 곳에 선언해야 합니다.')
        sources['sketch/sketch.ino'] = sketch.replace(flag, b'#define ROVER_TOF_ENABLED 1')
        sources['app.yaml'] = (
            'name: Q-ROVER Encoder Receiver ToF Recovery\n'
            'description: 장애물 또는 거리 미확인 시 제동하고 유효한 거리와 새 주행 명령을 기다립니다.\n'
            'ports:\n- 8765\nbricks: []\n'
        ).encode('utf-8')
    output = root / f'{app_name}.zip'
    with NamedTemporaryFile(dir=root, suffix='.zip', delete=False) as file:
        temporary = Path(file.name)
    try:
        with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
            for name, data in sources.items():
                archive.writestr(f'{app_name}/{name}', data)
        if output.exists():
            backups = root / 'backups'
            backups.mkdir(exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            with (backups / f'{app_name}_before_{stamp}.zip').open('xb') as file:
                file.write(output.read_bytes())
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tof', action='store_true', help='ToF 장애물 대기·재개 앱을 패키징합니다.')
    print(package(tof=parser.parse_args().tof))
