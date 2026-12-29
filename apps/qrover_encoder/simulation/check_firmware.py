"""실제 스케치를 호스트 C++로 컴파일해 안전정지 상태 전이를 시험한다.

Arduino/ToF/Bridge API만 모의 구현한다. UNO Q 빌드와 배선 검증은 별도다.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from receiver_source import read_receiver

ARDUINO = r'''
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
using std::min;
using std::abs;
constexpr double PI=3.14159265358979323846;
constexpr int OUTPUT=1,INPUT=0,RISING=1,HIGH=1,LOW=0;
inline unsigned long mockNow=1000;
inline unsigned long mockMicros=1000000;
inline int outputs[32]={};
inline unsigned long millis(){return mockNow;}
inline unsigned long micros(){return mockMicros;}
inline void analogWrite(int p,int v){outputs[p]=v;}
inline void digitalWrite(int p,int v){outputs[p]=v;}
inline void pinMode(int,int){}
inline void analogWriteResolution(int){}
inline void noInterrupts(){}
inline void interrupts(){}
inline int digitalPinToInterrupt(int p){return p;}
inline int interruptCalls=0;
inline void attachInterrupt(int,void(*)(),int){++interruptCalls;}
inline void delay(int){}
#define constrain(v,a,b) ((v)<(a)?(a):((v)>(b)?(b):(v)))
'''
BRIDGE = r'''
#pragma once
struct MockBridge{void begin(){} template<class T>void provide_safe(const char*,T){}};
inline MockBridge Bridge;
struct MockMonitor{void begin(){} template<class T>void print(T){} template<class T>void println(T){}};
inline MockMonitor Monitor;
'''
WIRE = r'''
#pragma once
#include <cstddef>
#include <cstdint>
inline int tofReadCalls=0,mockRange=500,mockDeviceStatus=11,mockI2cStatus=0;
inline bool sampleReady=true;
struct MockWire {
 int reg=0,index=0;
 void begin(){}
 void beginTransmission(uint8_t){}
 void write(uint8_t value){reg=value;}
 int endTransmission(){return mockI2cStatus;}
 size_t requestFrom(uint8_t,size_t count,bool){index=0;if(reg==0x13)++tofReadCalls;return count;}
 int read(){
  int byte=index++;
  if(reg==0xc0)return 0xee;
  if(reg==0x13)return sampleReady ? 1 : 0;
  if(byte==0)return mockDeviceStatus<<3;
  if(byte==10)return mockRange>>8;
  if(byte==11)return mockRange&0xff;
  return 0;
 }
};
inline MockWire Wire;
'''
TOF = r'''
#pragma once
inline int tofBeginCalls=0,tofPeriodMs=0;
struct VL53L0X {
 enum { RESULT_INTERRUPT_STATUS=0x13,RESULT_RANGE_STATUS=0x14,
        SYSTEM_INTERRUPT_CLEAR=0x0b,IDENTIFICATION_MODEL_ID=0xc0 };
 int last_status=0;
 void setTimeout(int){}
 bool init(){++tofBeginCalls;return true;}
 void startContinuous(int period){tofPeriodMs=period;}
 void writeReg(int,int){sampleReady=false;}
};
'''
HARNESS = r'''
#include <cstdio>
#include "sketch.ino"
int passed=0;
#define CHECK(x) do{if(!(x)){std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);return 1;}++passed;}while(0)
void reset(){
 mockNow=1000;lc=rc=0;state=0;stoppedAt=0;
 mockMicros=1000000;lastLeftEdgeUs=lastRightEdgeUs=0;
 tofStarted=rangeValid=true;rangeAt=mockNow;rangeMM=500;
 tofHold=0;tofClearSamples=0;pollAt=0;mockI2cStatus=0;
 mode=goal=0;controlAt=0;motors(0,0);
}
void rangeSample(int mm,int status=11,unsigned long interval=50){
 mockNow+=interval;mockRange=mm;mockDeviceStatus=status;sampleReady=true;rangePoll();
}
bool braked(){return outputs[LI1]==255&&outputs[LI2]==255&&outputs[RI1]==255&&outputs[RI2]==255;}
int leftPower(){return (outputs[LI1]-outputs[LI2])*LEFT_FORWARD_SIGN;}
int rightPower(){return (outputs[RI1]-outputs[RI2])*RIGHT_FORWARD_SIGN;}
int main(){
 setup();CHECK(tofBeginCalls==0);CHECK(interruptCalls==2);
 CHECK(roverStop()==0);mockNow+=249;startTofAfterStop();CHECK(tofBeginCalls==0);
 CHECK(roverPoll()==(ROVER_TOF_ENABLED ? TOF_SAMPLE_WAIT : 0));
 mockNow++;startTofAfterStop();CHECK(tofBeginCalls==ROVER_TOF_ENABLED);
 CHECK(tofPeriodMs==(ROVER_TOF_ENABLED ? 50 : 0));
 CHECK(outputs[BUZZER_PIN]==LOW);
 reset();CHECK(roverArrived()==0&&braked()&&outputs[BUZZER_PIN]==HIGH);
 mockNow+=119;updateArrivalBeep();CHECK(outputs[BUZZER_PIN]==HIGH);
 mockNow+=1;updateArrivalBeep();CHECK(outputs[BUZZER_PIN]==LOW);
 mockNow+=100;updateArrivalBeep();CHECK(outputs[BUZZER_PIN]==HIGH);
 mockNow+=119;updateArrivalBeep();CHECK(outputs[BUZZER_PIN]==HIGH);
 mockNow+=1;updateArrivalBeep();CHECK(outputs[BUZZER_PIN]==LOW&&!arrivalBeepActive);
 reset();CHECK(roverStep(1,1)==1);CHECK(roverArrived()==-7&&outputs[BUZZER_PIN]==LOW);
 roverStop();state=-5;CHECK(roverArrived()==-5&&outputs[BUZZER_PIN]==LOW);
 reset();
 mockNow+=10;rangePoll();CHECK(tofReadCalls==ROVER_TOF_ENABLED);
 reset();CHECK(roverStep(1,5)==1);control();CHECK(leftPower()>0&&rightPower()>0);
 lc=rc=5;controlAt=0;control();CHECK(state==0&&braked());
 reset();roverStep(1,5);mockNow+=HEARTBEAT_MS+1;rangeAt=mockNow;control();CHECK(state==-3&&braked());
 CHECK(roverStop()==-3);CHECK(roverStep(1,1)==-3);
#if ROVER_TOF_ENABLED
 reset();CHECK(roverStep(1,5)==1);control();CHECK(!braked());
 rangeSample(120);control();CHECK(state==0&&braked()&&roverPoll()==TOF_WAIT);
 CHECK(roverStep(1,5)==TOF_WAIT&&braked());CHECK(roverStop()==0&&roverPoll()==TOF_WAIT);
 rangeSample(150);rangeSample(160);CHECK(roverPoll()==TOF_WAIT);
 rangeSample(149);CHECK(tofClearSamples==0);
 rangeSample(150);rangeSample(160);rangeSample(0,4);CHECK(tofClearSamples==0&&roverPoll()==TOF_WAIT);
 rangeSample(160);rangeSample(160);rangeSample(160,11,150);CHECK(tofClearSamples==1&&roverPoll()==TOF_WAIT);
 rangeSample(150);CHECK(roverPoll()==TOF_WAIT);
 rangeSample(150);CHECK(roverStep(1,5)==TOF_WAIT&&braked());
 mockNow+=TOF_MAX_AGE_MS;CHECK(roverPoll()==TOF_WAIT&&braked());
 rangeSample(150);rangeSample(150);rangeSample(150);CHECK(roverPoll()==0&&braked()&&state==0);
 control();CHECK(braked());CHECK(roverStep(1,5)==1);control();CHECK(!braked());
 reset();rangeSample(100);CHECK(roverStep(1,5)==TOF_WAIT&&braked());
 mockNow+=TOF_MAX_AGE_MS;CHECK(roverPoll()==TOF_WAIT&&braked());
 reset();CHECK(roverStep(1,5)==1);rangeSample(110);CHECK(roverPoll()==TOF_WAIT&&braked()&&state==0);
 reset();CHECK(roverStep(1,5)==1);control();mockNow+=150;control();
 CHECK(state==0&&braked()&&roverPoll()==TOF_SAMPLE_WAIT);
 CHECK(roverStep(1,5)==TOF_SAMPLE_WAIT&&braked());
 rangeSample(150);rangeSample(150);CHECK(roverPoll()==TOF_SAMPLE_WAIT);
 rangeSample(65535,4);CHECK(roverPoll()==TOF_SAMPLE_WAIT&&braked());
 rangeSample(160,11,5000);CHECK(roverPoll()==TOF_SAMPLE_WAIT);
 rangeSample(150);CHECK(roverPoll()==TOF_SAMPLE_WAIT);
 rangeSample(150);CHECK(roverPoll()==0&&braked()&&state==0);
 CHECK(roverStep(1,5)==1);control();CHECK(!braked());
 mockI2cStatus=2;rangeSample(160);control();CHECK(roverPoll()==TOF_SAMPLE_WAIT&&braked());
 mockI2cStatus=0;rangeSample(100);CHECK(roverPoll()==TOF_WAIT&&braked());
 reset();tofStarted=false;tofStartup=TofStartup::Attempted;
 CHECK(roverPoll()==-5&&braked());CHECK(roverStep(1,5)==-5);
#else
 reset();rangeValid=false;rangeAt=0;rangeMM=0;CHECK(roverStep(1,5)==1);
 control();CHECK(state==1&&!braked());CHECK(roverStop()==0&&braked());
 reset();rangeMM=1;CHECK(roverStep(1,5)==1);control();CHECK(state==1&&!braked());
 mockNow+=150;control();CHECK(state==1&&!braked());roverStop();
#endif
 reset();roverStep(1,5);mockNow+=STALL_MS+1;rangeAt=heartbeat=mockNow;control();CHECK(state==-9&&braked());
 reset();roverStep(1,5);lc=4;controlAt=0;control();CHECK(state==-10&&braked());
 reset();roverStep(2,1);rc=8;control();CHECK(state==1);
 CHECK(rightPower()==0&&leftPower()>0);
 lc=1;controlAt=0;control();CHECK(state==0&&braked());
 reset();roverStep(3,1);lc=8;control();CHECK(state==1);
 CHECK(leftPower()==0&&rightPower()>0);
 mockNow+=STALL_MS+1;rangeAt=heartbeat=mockNow;control();CHECK(state==-9&&braked());
 reset();roverStep(1,5);mockNow+=JOB_MS+1;rangeAt=heartbeat=mockNow;control();CHECK(state==-6&&braked());
 reset();roverStep(1,5);CHECK(roverStep(1,2)==-7&&braked());CHECK(roverPoll()==-7);
 reset();CHECK(roverStep(9,1)==-7&&braked());
 reset();CHECK(roverStep(1,9)==-7&&braked());
 reset();CHECK(roverStep(2,3)==-7&&braked());
 reset();CHECK(roverStep(3,0)==-7&&braked());
 reset();stoppedAt=mockNow;CHECK(roverStep(1,1)==-8&&braked());
 reset();CHECK(roverStep(2,1)==1);control();CHECK(leftPower()>0&&rightPower()<0);
 reset();CHECK(roverStep(3,1)==1);control();CHECK(leftPower()<0&&rightPower()>0);
 reset();onL();onR();unsigned long l,r;snapshot(l,r);CHECK(l==1&&r==1);
 onL();onR();snapshot(l,r);CHECK(l==1&&r==1);
 mockMicros+=ENCODER_MIN_EDGE_US-1;onL();onR();snapshot(l,r);CHECK(l==1&&r==1);
 mockMicros+=1;onL();onR();snapshot(l,r);CHECK(l==2&&r==2);
 lastLeftEdgeUs=0xFFFFFF00UL;mockMicros=1000;onL();CHECK(lc==2);
 mockMicros=2000;onL();CHECK(lc==3);
 reset();roverStep(1,5);lc=1;controlAt=0;control();
 CHECK(leftPower()==FORWARD_PWM-(int)KP&&rightPower()==MAX_PWM);
 reset();roverStep(2,1);control();CHECK(leftPower()==FINE_TURN_PWM&&rightPower()==-FINE_TURN_PWM);
 reset();roverStep(1,5);lc=5;rc=4;controlAt=0;control();CHECK(leftPower()==0&&rightPower()>0);
 CHECK(roverStop()==0&&braked());
 std::printf("firmware checks passed: %d (ToF %s, encoder enabled)\n",passed,ROVER_TOF_ENABLED?"enabled":"disabled");return 0;
}
'''



def compiler():
    env = os.environ.copy()
    for name in ('g++', 'clang++'):
        path = shutil.which(name)
        if path:
            return [path], env, False
    vsroot = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Microsoft Visual Studio'
    matches = sorted(vsroot.glob('*/Community/VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe'))
    if matches:
        exe = matches[-1]
        version = exe.parents[3]
        kits = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Windows Kits/10'
        versions = sorted((kits / 'Include').glob('*'))
        if not versions:
            raise RuntimeError('Windows SDK가 필요합니다.')
        sdk = versions[-1].name
        env['INCLUDE'] = os.pathsep.join(str(p) for p in
            (version / 'include', kits / 'Include' / sdk / 'ucrt', kits / 'Include' / sdk / 'shared', kits / 'Include' / sdk / 'um'))
        env['LIB'] = os.pathsep.join(str(p) for p in
            (version / 'lib/x64', kits / 'Lib' / sdk / 'ucrt/x64', kits / 'Lib' / sdk / 'um/x64'))
        return [str(exe)], env, True
    raise RuntimeError('C++ 컴파일러를 찾지 못했습니다. Visual Studio C++ 또는 g++/clang++를 설치하세요.')


def main():
    command, env, msvc = compiler()
    with tempfile.TemporaryDirectory(prefix='rover_firmware_') as temporary:
        folder = Path(temporary)
        for name, text in (('Arduino.h', ARDUINO), ('Arduino_RouterBridge.h', BRIDGE),
                           ('Wire.h', WIRE), ('VL53L0X.h', TOF), ('sketch.ino', read_receiver('sketch/sketch.ino')),
                           ('test.cpp', HARNESS)):
            (folder / name).write_text(text, encoding='utf-8')
        if msvc:
            args = ['/nologo', '/EHsc', '/std:c++17', '/utf-8', '/I.', '/DWHEEL_TUNING_VERIFIED=1',
                    'test.cpp', '/Fe:test.exe']
            executable = folder / 'test.exe'
        else:
            args = ['-std=c++17', '-I.', '-DWHEEL_TUNING_VERIFIED=1', 'test.cpp', '-o', 'test.exe']
            executable = folder / 'test.exe'
        flag = '/D' if msvc else '-D'
        for options in ([], [flag + 'ROVER_TOF_ENABLED=1']):
            built = subprocess.run([*command, *args, *options], cwd=folder, env=env, capture_output=True, text=True)
            if built.returncode:
                raise RuntimeError(built.stdout + built.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            print(result.stdout, end='')
        # 작업자가 저장한 현재 값과 무관하게 미승인(0) 상태의 빌드 차단을 검증한다.
        without_flag = [arg.replace('WHEEL_TUNING_VERIFIED=1', 'WHEEL_TUNING_VERIFIED=0') for arg in args]
        blocked = subprocess.run([*command, *without_flag], cwd=folder, env=env, capture_output=True, text=True)
        if blocked.returncode == 0:
            raise AssertionError('미보정 펌웨어 빌드가 차단되지 않았습니다.')
        print('uncalibrated firmware build: blocked as expected')


if __name__ == '__main__':
    main()
