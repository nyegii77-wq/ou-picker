# 오늘의 오버/언더 픽 (FootyStats)

매일 자동으로 FootyStats의 당일 경기를 전부 분석해서
두 팀 지표가 같은 방향을 가리키고 차이가 가장 큰 **TOP 2 경기**를
`A vs B 2.5 오버`, `C vs D 3.5 언더` 형식으로 보여주는 사이트입니다.

## 계산 방식
1. 경기마다 기준점 = 북메이커 메인 라인 (0.5~4.5 중 오버·언더 배당이 가장 비슷한 라인)
2. 팀별 `평균득점 + 평균실점` = 그 팀 경기의 평균 총골수
3. 홈팀·원정팀 각각 이 값에서 그 경기 기준점을 뺀다
4. 둘 다 +면 오버, 둘 다 −면 언더 (방향이 엇갈리면 제외)
5. 오버·언더 구분 없이 두 팀 차이의 합(절대값)이 큰 순서대로 TOP 2 선정
6. 배당 정보가 없는 경기와 시즌 경기수가 4경기 미만인 팀이 있는 경기는 제외 (초반 표본 부족)

## 설치 (무료, 10분)
1. **FootyStats API 키 발급**: https://footystats.org/api 에서 가입·구독 후
   설정에서 분석할 리그를 선택하세요. (선택한 리그 경기만 나옵니다)
2. **GitHub 저장소 만들기**: 이 폴더 내용을 새 저장소에 그대로 올립니다.
3. **API 키 등록**: 저장소 → Settings → Secrets and variables → Actions →
   *New repository secret* → 이름 `FOOTYSTATS_KEY`, 값에 키 입력
4. **사이트 켜기**: Settings → Pages → Source: *Deploy from a branch* →
   Branch `main`, 폴더 `/docs` → Save
   → `https://<아이디>.github.io/<저장소이름>/` 주소가 생깁니다.
5. **첫 실행**: Actions 탭 → *Daily O/U picks* → *Run workflow*

이후로는 매일 **09:07, 15:07 (한국시간)** 자동 갱신됩니다.

## 옵션 (Settings → Secrets and variables → Actions → Variables 탭)
| 이름 | 기본값 | 설명 |
|---|---|---|
| `TOP_N` | `2` | 뽑을 경기 수 |
| `OU_LINE` | (빈칸) | 배당이 없는 경기에 쓸 기준점. 빈칸이면 그 경기 제외 |
| `SPLIT` | `overall` | `overall`=시즌 전체 평균, `venue`=홈팀은 홈경기·원정팀은 원정경기 평균 |
| `MIN_PLAYED` | `4` | 최소 시즌 경기수 |

갱신 시간은 `.github/workflows/daily.yml`의 `cron` 줄에서 바꿀 수 있어요 (UTC 기준, 한국시간 −9시간).

## 로컬 실행
```
FOOTYSTATS_KEY=내키 python3 scripts/update.py
cd docs && python3 -m http.server   # http://localhost:8000
```

통계 참고용이며 결과를 보장하지 않습니다.
