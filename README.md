# GitHub 趨勢雷達

給非工程背景讀者的 GitHub 專案週報：以繁體中文介紹用途與開始方式，提供分類、關鍵字、搜尋及收藏。

**網站：https://jefferyaloha168.github.io/github-trend-radar/**

每週一 **13:30（台北時間）** 由 ChatGPT 排程啟動 Codex 更新，完成後回報結果與原網址。首頁時間是實際擷取時間；搜尋未完整成功時保留上一份資料。

- 本週爆紅：有可靠的近 7 天星數增量 ≥100，且近30天維護。
- 千星專案：累積 ≥1,000 星，近90天維護，非本週爆紅。
- 沿用既有關鍵字、分類與歷史資料；快照只比較正好相隔7天，臨時補跑不會把10天成長當成一週。
- 中文優先，點卡片可看全文與原文，也可勾選顯示原文。可只看已收藏、清除篩選，搜尋包含使用方式。
- 收藏保存在原網址的瀏覽器中，更新不會清除；不同裝置不會同步。

## 專案結構

`index.html` 是程式產生的正式單檔網站。`radar/index.html` 是介面模板，`radar/update_radar.py` 是 Python 標準函式庫更新器，`radar/history/` 保存星數、譯文及導讀。`radar/tools/weekly_helper.py` 產生 AI 待辦與 README 節錄。

開發與更新步驟見 [MAINTENANCE.md](MAINTENANCE.md)，長期守則見 [AGENTS.md](AGENTS.md)。程式可在 Linux／Windows 執行，不寫入 OneDrive、不自行推送。只在檢查完畢後提交與推送同一專案。

```sh
python radar/update_radar.py
python radar/tools/weekly_helper.py status
python -m unittest discover -s tests -v
```

資料來自 GitHub Trending、Search API（Application Programming Interface，程式介面）及星數快照。每個搜尋取星數前40筆，另有顯示上限，並非所有 GitHub 專案。人工導讀不是每週全量重新核實，部署或商用前請以專案當前 README 與授權為準。

下載宣傳品質篩選：同時出現 Windows 10/11 宣傳模板，且有多個下載導向標籤或近7天成立的項目，標記來源與授權待查證，預設隱藏但可勾選查看；不刪除資料，也不宣稱惡意程式判定。待查證項目不自動給安裝導讀。
