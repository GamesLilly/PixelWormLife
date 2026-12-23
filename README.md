# PixelWormLife

픽셀 단위의 정수 격자에서 자동으로 먹이를 찾고 성장하는 지렁이를 관찰하는 인공 생명 시뮬레이션입니다.

## 실행

Windows에서는 **`run.bat`** 을 실행합니다. 실행 스크립트가 Python 3.15를 우선 선택하고, 프로젝트 전용 `.venv`를 만든 뒤 `requirements.txt`의 pygame-ce를 설치합니다. Python 3.15가 없다면 Python 3.14 또는 시스템 기본 Python을 사용합니다.

```bat
run.bat
```

## 현재 구현

- 한 칸의 크기가 정확히 1픽셀인 정수 좌표 월드
- 상하좌우 4방향으로 한 틱에 1칸씩 이동
- 자동 먹이 탐색: 4방향 BFS로 도달 가능한 먹이를 탐색하고, 현재 목표까지는 직선 이동을 우선 사용
- 먹이를 먹으면 에너지를 회복하고 몸통이 점진적으로 성장
- 에너지 고갈 또는 자기 몸에 막히면 생존 종료
- 몸통은 원형 버퍼로 저장하며, 보통 이동에서는 기존 좌표를 밀거나 복사하지 않고 꼬리 슬롯을 재활용
- 지렁이마다 독립된 `WormWorld`, 난수 생성기, 먹이 맵, 점유 맵, 몸통 및 에너지 상태를 가질 수 있는 구조
- 첫 실행 화면에는 지렁이 한 마리와 그 지렁이의 월드만 표시

## 조작

| 키 | 기능 |
|---|---|
| `Space` | 일시정지 / 재개 |
| `+` / `-` | 시뮬레이션 배속 변경 (1x~16x) |
| `R` | 새 시드로 현재 월드 재시작 |
| `Esc` | 종료 |

## 구조

```text
PixelWormLife/
├─ .github/workflows/ci.yml
├─ tests/test_simulation.py
├─ wormsim/
│  ├─ __init__.py
│  ├─ app.py       # pygame-ce 화면 및 입력
│  └─ core.py      # 정수 격자, 원형 버퍼, 먹이 탐색 및 월드 상태
├─ main.py
├─ requirements.txt
└─ run.bat
```

시뮬레이션 코어는 pygame-ce와 분리되어 있어 헤드리스 테스트가 가능합니다. 여러 마리로 확장할 때는 `WormWorld` 인스턴스를 추가하면 각 지렁이가 별도의 평면과 먹이 환경을 사용합니다.

## 테스트

```bat
python -m unittest discover -s tests -v
```

GitHub Actions는 Python 3.15에서 소스 컴파일, 시뮬레이션 단위 테스트, pygame-ce import, 의존성 검사를 실행합니다.
