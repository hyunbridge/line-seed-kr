# LINE Seed KR Webfont

`LINE Seed sans KR`의 self-hosted 웹폰트 패키지입니다. jsDelivr로 배포됩니다.

## 사용법

웹 페이지의 `<head>`에 CSS를 추가하고, 원하는 요소에 `font-family`를 지정하면 됩니다.

```html
<link rel="preconnect" href="https://cdn.jsdelivr.net" />
<link
  rel="stylesheet"
  href="https://cdn.jsdelivr.net/gh/hyunbridge/line-seed-kr@v1/dist/style.min.css"
  integrity="sha256-PReb484PPYJDbGU9nWdIbfUXNqR+5FNIAuI00Dax9y8="
  crossorigin="anonymous"
/>
```

```css
body {
  font-family: "LINE Seed sans KR", sans-serif;
}

h1 {
  font-weight: 700;
}
```

CSS는 weight와 `unicode-range`별로 분리되어 있어 브라우저가 필요한 subset만 내려받습니다.

`@import`를 쓰는 경우에는 CSS 파일 맨 위에 한 줄만 추가하면 됩니다:

```css
@import url("https://cdn.jsdelivr.net/gh/hyunbridge/line-seed-kr@v1/dist/style.min.css");
```

## 배포 파일

- `dist/style.min.css`
- `dist/style.min.css.sha256`
- `dist/w/*.woff2`

`style.min.css`는 `font-family: "LINE Seed sans KR"`를 기준으로 구성되어 있습니다.

## 직접 빌드하기

`dist/`을 직접 재생성하려면 아래 방법을 따르세요.

**의존성**

- Python 3.10+
- `fonttools`, `brotli`

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 build_subset.py
```

**소스 파일 준비**

빌드 전에 LINE Seed KR 원본 폰트를 직접 받아서 아래 경로에 놓아야 합니다:

- [LINE Seed KR](https://seed.line.me/index_kr.html) → `source/woff2/LINESeedKR-{Th,Rg,Bd}.woff2`

**coverage 전략**

| 옵션           | 동작                                        |
| -------------- | ------------------------------------------- |
| `intersection` | 세 weight에 모두 있는 코드포인트만 (기본값) |
| `regular`      | Regular에 있는 코드포인트만                 |
| `union`        | 어느 weight에든 있으면 포함                 |

```bash
python3 build_subset.py --coverage-strategy union
```

디버그용 manifest가 필요하면 `--emit-manifest`를 추가하세요.

빌드가 끝나면 `dist/style.min.css`, `dist/style.min.css.sha256`, `dist/w/*.woff2`가 생성됩니다.

## 참고

- upstream 폰트 파일은 저장소에 포함되지 않습니다.
- Unicode range 템플릿은 Google Fonts Korean 자료를 기반으로 하였습니다.
- [seed.line.me](https://seed.line.me/index_en.html) · [googlefonts/korean](https://github.com/googlefonts/korean) · [font101](https://rsheeter.github.io/font101/)

## 라이선스

- 코드: MIT
- LINE Seed 폰트: LY Corp. / SIL Open Font License 1.1
- Unicode range 템플릿: Google Fonts Korean 자료 기반
