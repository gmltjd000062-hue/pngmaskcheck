# pngmaskcheck 사용법

[English](README.md) · [실험 결과](VALIDATION.md) · [비교 원리와 규격](PROTOCOL.md) · [2028 연구 과제](CHALLENGE.md) · [MIT 라이선스](LICENSE)

포스터의 날짜만 고쳤는데 주변 사진이나 투명한 테두리까지 달라졌는지 확인할 때 쓰는 도구입니다. 원본과 수정본을 읽어 편집을 허용한 영역 밖에서 바뀐 픽셀 수와 첫 위치를 알려줍니다. 파일은 컴퓨터 안에서만 읽고 검사합니다.

**원본을 검수자에게 보낼 수 없다면** 원본 보유자와 편집자가 각각 7,880바이트짜리 기록을 만들 수 있습니다. 검수자는 기록 두 개만 받아 보호 영역에서 바뀐 위치를 찾습니다. 투명한 픽셀에 숨은 색상 변화도 검출합니다.

## 설치 없이 실험해 보기

[실험실 ZIP 다운로드](https://github.com/gmltjd000062-hue/pngmaskcheck/releases/download/v0.2.0/pngmaskcheck-lab-0.2.0.zip) 후 압축을 풀고 `receipt-lab.html`을 브라우저에서 여세요. 인터넷 연결 없이 동작합니다.

1. **16K 네 모서리**를 고르고 좌표를 선택하면 보호 픽셀 99,532,800개 중 어느 지점이 바뀌었는지, 어떤 검사 칸이 그 위치를 특정하는지 확인할 수 있습니다.
2. **다섯 점**과 **여섯 점**을 번갈아 누르면 처음에는 두 사례 모두 483칸 중 같은 99칸에 변화가 표시됩니다.
3. **92바이트 응답 두 개 확인**을 누르면 두 사례가 구분됩니다. 여섯 번째 변경점은 맨 왼쪽 위 (0, 0)입니다.

이는 실험용 PNG를 만들어 얻은 수치입니다. 서로 다른 검증값이 우연히 같아지는 경우를 배제하고 양쪽이 같은 규칙으로 정확히 기록했다면 보호 영역의 네 지점까지 위치를 특정할 수 있습니다. 그보다 많으면 배치에 따라 검수 결과가 달라집니다. 기록으로 변경 패턴과 위치를 유추할 수 있으며, 작성자의 신원과 원본의 진위는 별도로 확인해야 합니다.

## 2028년까지 풀고 싶은 문제

원본을 보유한 팀과 AI 편집팀이 각각 8,192바이트 이하의 기록만 보내도 외부 검수자가 16K 이미지의 임의의 변경점 16개를 한 번에 찾아내는 것이 목표입니다. 지금은 네 곳까지 수학적으로 설명할 수 있습니다. 특정 배열에서 48곳을 복원한 실험과 임의의 배치에서 성립하는 범위를 구분합니다. 검수자가 결과를 재현하거나 반례를 제출할 수 있도록 [시험 조건과 평가 방법](CHALLENGE.md)을 공개합니다.

## 설치와 첫 실행

Python 3.10 이상이 필요합니다. [최신 배포판](https://github.com/gmltjd000062-hue/pngmaskcheck/releases/latest) 아래의 **Source code (zip)**을 받아 압축을 풀었다면 해당 폴더에서 마지막 두 줄만 실행하세요. Git을 사용한다면 가상 환경에서 아래 네 줄을 실행하세요.

```sh
git clone https://github.com/gmltjd000062-hue/pngmaskcheck.git
cd pngmaskcheck
python -m pip install .
python example.py
```

예제는 가로 4픽셀, 세로 2픽셀인 임시 파일을 사용합니다. 두 경우 모두 허용한 두 픽셀을 바꿉니다. 두 번째 파일에는 오른쪽 아래 픽셀의 투명도 값이 0에서 1로 바뀐 차이가 하나 더 있습니다.

```text
clean: pass  inside=2  outside=0/6  first=None  max_delta=0
leak: fail  inside=2  outside=1/6  first=(3, 1)  max_delta=1
```

첫 줄은 보호한 6픽셀이 모두 일치합니다. 둘째 줄은 그중 1픽셀이 달라졌고 첫 위치가 가로 3, 세로 1이라는 뜻입니다. 좌표는 왼쪽 위에서 0부터 셉니다.

## 두 곳에서 기록을 만들어 비교하기

큰 이미지에는 `python -m pip install ".[fast]"`로 NumPy 가속 기능을 추가할 수 있습니다.

원본과 마스크를 먼저 정하고 작업마다 새 키를 만듭니다. 접근 권한을 제한한 개인 폴더에서 실행하세요. Windows에서는 키 파일이 상위 폴더 권한을 상속합니다. 키는 원본 보유자와 편집자끼리만 안전하게 공유합니다.

```sh
pngmaskcheck-receipt keygen --out job.key
```

원본 보유자는 첫 줄을, 편집자는 둘째 줄을 실행합니다. 두 사람은 같은 마스크와 작업 키를 사용합니다.

```sh
pngmaskcheck-receipt make original.png -m allowed.png --key-file job.key --out a.pmc
pngmaskcheck-receipt make edited.png -m allowed.png --key-file job.key --out b.pmc
```

검수자는 두 기록을 실험실에서 열거나 다음 명령으로 확인합니다. 확장 검사에서도 위치가 불확실하면 `overflow`와 확인된 최소 변경 수가 표시됩니다. 이때 종료 코드는 1입니다.

```sh
pngmaskcheck-receipt compare a.pmc b.pmc --expand --json
```

결과 사유가 `ambiguous`이면 원본 보유자와 편집자가 같은 순서의 두 기록을 받아 각자 응답을 만듭니다. 아래 첫 줄과 둘째 줄이 각자의 명령입니다. 검수자는 셋째 줄로 응답을 대조합니다.

```sh
pngmaskcheck-receipt answer original.png a.pmc b.pmc -m allowed.png --key-file job.key --out a.pma
pngmaskcheck-receipt answer edited.png a.pmc b.pmc -m allowed.png --key-file job.key --out b.pma
pngmaskcheck-receipt compare a.pmc b.pmc --answers a.pma b.pma --json
```

AI 편집 과정에서 중간에 바꿨다가 마지막에 복구한 부분도 확인하려면 같은 키와 허용 범위로 만든 기록을 차례대로 지정하세요. `restored_at_end`가 참이면 최종 보호 영역은 일치하지만 중간 단계에서 변경이 발생한 것입니다.

```sh
pngmaskcheck-receipt trace a.pmc intermediate.pmc final.pmc --expand --json
```

## 내 파일 검사하기

```sh
pngmaskcheck "원본.png" "수정본.png" --mask "날짜 영역.png"
```

마스크는 원본과 크기가 같은 흑백 PNG로 준비합니다. **검은색은 보호할 곳이고, 값이 1 이상인 곳은 수정을 허용합니다.** 경계에 옅은 회색이 있어도 수정 허용 영역에 들어갑니다. 마스크를 생략하면 전체를 비교합니다.

여러 번 고쳤다면 처음 고른 원본을 기준으로 수정이 허용된 영역을 모두 지정하세요. 마스크가 겹치는 부분은 한 번만 셉니다.

```sh
pngmaskcheck "원본.png" "최종.png" -m "날짜.png" -m "로고.png" --json > report.json
```

원본이 여러 버전이면 처음 확인한 원본의 SHA-256 값 64자리를 `--master-sha256` 뒤에 넣으세요. 파일이 다시 압축됐거나 다른 원본을 선택했을 때 감지할 수 있습니다. 일반 픽셀 비교는 압축 방식과 메타데이터를 무시합니다.

| 종료 코드 | 결과 | 해석 |
| ---: | --- | --- |
| 0 | `pass` | 보호 영역의 모든 픽셀이 일치합니다. |
| 1 | `fail` | 보호 영역에서 바뀐 픽셀이 있습니다. |
| 2 | `error` | 파일과 크기, 색상 모드, 원본 해시를 확인하세요. |
| 3 | `no_coverage` | 마스크가 화면 전체를 덮어 검사할 보호 영역이 없습니다. |

## 결과 읽기

- `outside_changed`는 보호 영역에서 바뀐 픽셀 수이고 `outside_pixels`는 보호 영역의 전체 픽셀 수입니다. 한 픽셀에서 여러 채널이 바뀌어도 한 번만 셉니다.
- `inside_changed`는 허용 영역 안에서 바뀐 픽셀 수입니다. 의도한 수정이 제대로 반영됐는지는 따로 확인하세요.
- `first_difference`는 위에서 아래로 한 줄씩, 각 줄에서는 왼쪽부터 검사했을 때 처음 발견한 보호 영역의 변경 좌표입니다.
- `outside_bbox`는 변경 위치를 감싼 사각형입니다. 왼쪽과 위쪽 좌표는 포함하고 오른쪽과 아래쪽 좌표는 제외합니다.
- `outside_mae`는 보호 영역 전체에서 채널별 차이의 절댓값을 평균한 수치입니다. `max_delta`는 가장 큰 채널 차이입니다. 검사할 영역이 없으면 두 값 모두 `null`입니다.
- JSON에는 파일별 SHA-256과 크기, 색상 모드도 들어갑니다. 입력 오류는 표준 오류로 출력되며 로컬 경로가 포함될 수 있습니다.

## 지원 형식

원본과 수정본은 가로·세로 크기와 색상 모드가 같은 8비트 단일 PNG여야 합니다. 회색조, 회색조와 알파, RGB, RGBA를 지원합니다. 마스크는 알파가 없는 1비트 또는 8비트 회색조 PNG를 사용합니다. 팔레트, 특정 색을 투명하게 처리하는 방식, 애니메이션, 16비트 이미지는 입력 오류로 처리합니다.

색상 관리나 표시 방향 변환을 적용하기 전의 픽셀을 비교합니다. 완전히 투명한 픽셀에 저장된 RGB 값과 알파값도 검사합니다. 테스트는 프로젝트 폴더에서 `python -m unittest -v`로 실행할 수 있습니다.

## 오류를 발견했을 때

[이슈 게시판](https://github.com/gmltjd000062-hue/pngmaskcheck/issues)에 Python과 Pillow 버전, 실행한 명령, 예상 결과와 실제 종료 코드를 적어 주세요. 원본 사진을 공개하기 어려우면 [예제](example.py)처럼 작은 숫자 배열로 같은 현상을 보여 주시면 됩니다. 경로에 들어 있는 개인 정보는 지워 주세요.

비교 방식을 수정할 때는 문제를 재현하는 테스트를 추가하고 전체 테스트를 실행해 주세요. JSON 항목이나 좌표 기준, 종료 코드가 달라지면 한국어와 영어 사용법도 함께 수정해 주세요.
