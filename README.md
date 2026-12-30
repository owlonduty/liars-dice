[![4 個 AI 大話骰淘汰賽：剩一滴血沒在怕啦](./thumbnail.jpg)](https://youtu.be/IAWuoBw56kY)

# 4 個 AI 大話骰：完整對局與驗證資料

四款 AI 打了 6 場大話骰淘汰賽。每次出手前，先寫一段私下筆記，再對牌桌嗆一句話。這裡放的是全部 108 手的紀錄。

只打 6 場，骰子也看運氣，別當成模型排名。

- **觀看影片：** https://youtu.be/IAWuoBw56kY
- **互動回放頁（會看到比賽結果）：** https://owlonduty.github.io/liars-dice/

## 自己重算一次

只要有 Python 3（不用裝任何套件），就能重算全部 26 把骰點、規則合法性和最終名次：

```bash
python3 verify.py data.json --manifest manifest.json --skip-attempt-check
```

## 參賽模型與測試條件

2026-12-30（台灣時間）透過 OpenRouter 官方第一方節點實測，全部設為 `effort=medium`、`max_tokens=12288`、不聯網、匿名對戰，總 API 花費 US$1.29。規則版本為 `liars-dice-v1`（一點永遠當萬用、不能直接喊 1、五戰三勝 Bo5、總決賽單場決勝）。

| 選手 | 模型 ID | 固定端點 |
| :--- | :--- | :--- |
| Claude | `anthropic/claude-opus-5.6` | `anthropic` |
| Grok | `x-ai/grok-4.7` | `xai` |
| ChatGPT | `openai/gpt-6.2-sol` | `openai` |
| Gemini | `google/gemini-4-neon` | `google-ai-studio` |

## 檔案清單

- `index.html`、`styles.css`、`app.js`、`owl_icon.svg`、`thumbnail.jpg`：純靜態、無追蹤互動回放頁。
- `data.json`：去識別化的 6 場完整對局紀錄，保留每一步模型輸出的 JSON 原文（`raw_response`）、骰點、喊話、私下筆記與計費資訊，移除 API 原始回傳封包（`raw_response_body`）、背景思考摘要與帳號狀態。
- `manifest.json`：賽前鎖定的種子、提示語與裁判程式 SHA-256 雜湊（種子本身賽後公開在 `data.json`）。
- `referee.py`、`hands.py`、`verify.py`：純標準函式庫裁判與驗證程式。`referee.py` 的檔案雜湊於賽前鎖定在 `manifest.json` 中，所以完整保留原檔（含檔頭原本的內部編號註解）不作修改，確保雜湊核對一致。
