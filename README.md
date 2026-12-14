# 한국 게임 최저가 페이지

## 설치 (약 15분, GitHub 계정 필요)
1. https://isthereanydeal.com 가입 → 이메일 인증 → My Apps 에서 앱을 만들고 API 키 복사
2. GitHub 에서 새 Public 저장소를 만들고 이 폴더의 파일을 모두 올리기
   - `.github/workflows/update.yml` 이 빠지기 쉽습니다.
     웹에서는 Add file → Create new file 에 이 경로를 입력하고 내용을 붙여넣으세요.
3. Settings → Secrets and variables → Actions → New repository secret
   - 이름 `ITAD_API_KEY`, 값은 1번의 키 (키를 코드에 적지 마세요)
   - (선택) `DISCORD_WEBHOOK`: 디스코드 채널의 웹후크 주소
4. Settings → Pages → Source 를 **GitHub Actions** 로 선택
5. Actions → update-prices → Run workflow
6. `https://<아이디>.github.io/<저장소이름>/` 주소를 공유

## 닌텐도 게임 추가
한국 스토어에서 게임 페이지를 열고 주소의 14자리 숫자(7001로 시작)를 `nintendo.json` 에 넣습니다.

    [
      {"nsuid": "여기에14자리숫자", "title": "게임 이름"},
      {"nsuid": "여기에14자리숫자", "title": "게임 이름"}
    ]

## 알아둘 점
- PC 목록은 ITAD 의 인기 순위(찜+보유) 100개입니다. 한국 인기 순위가 아닙니다.
- Steam 과 닌텐도 가격 API 는 비공식이라 예고 없이 바뀔 수 있습니다.
- 상점별로 원화가 아닌 가격은 따로 표시하며, 최저가 계산에서 제외합니다.
- ITAD 이용 조건: 출처 링크 유지, 제공된 구매 링크와 가격을 바꾸지 않기,
  ITAD 와 경쟁하는 서비스 금지. 공개 전에 최신 약관을 확인하고,
  걱정되면 api@isthereanydeal.com 에 문의하세요.
  https://github.com/IsThereAnyDeal/API/blob/master/TERMS_OF_SERVICE.md
