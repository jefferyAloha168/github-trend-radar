# 每次更新流程

1. 使用同一專案最新 `main`。若工作區已有修改，保留修改並使用乾淨的獨立 checkout。確認 GitHub 存取有效，不變更原網址。
2. `python radar/update_radar.py` 擷取 Trending、237 組 GitHub 搜尋、必要維護日期，計算並建置。約數分鐘；回傳非零即停止發佈，回報原因。記錄失敗原因；確認為暫時錯誤並修復／重試後，才可重新執行，不得掩蓋失敗。
3. `python radar/tools/weekly_helper.py status`；`python radar/tools/weekly_helper.py pending`。只讀待辦及必要原文，避免將整份 data.js 或歷史資料送進模型。
4. 讀 `radar/tools/work/pending_plain.txt`，依原始描述撰寫 `radar/share/plain_additions.json`，格式 `{16位hex_key: 繁體中文白話介紹}`。避免無根據功能、費用、授權或成效。沒有內容不能編造；投資交易加「不構成投資建議」。
5. `python radar/tools/weekly_helper.py readmes 200`，讀 `radar/tools/work/readmes.txt` 中的來源與節錄；若安裝或授權資訊不夠，讀列出的完整 README。只為成功抓到且有根據的待辦產出 `radar/share/usage_additions.json`。官方線上入口優先，其次下載或由工程人員部署；不能拿分類推測冒充已核實的安裝方式。抓不到則保留待辦，下次重試。
6. 分別先 `python radar/tools/weekly_helper.py check plain`／`check usage`。成功後執行 `python radar/update_radar.py --merge-plain radar/share/plain_additions.json`／`--merge-usage radar/share/usage_additions.json`。沒有新待辦不要重寫既有成果；只重新建置可用 `--republish`，它不改擷取日期。
7. `python -m unittest discover -s tests -v`；核對資料日期、筆數、warnings、待辦數、產生的 index.html 與 data.js 一致。純資料更新不需每次跑完整瀏覽器測試；介面修改需檢查桌機、手機、搜尋、收藏與鍵盤操作。
8. 檢查差異，只提交本次來源／資料／快取／產生的根目錄 index.html／待辦。不要提交 tools/work、logs、additions 或憑證。若遠端已有新 commit，重新整合最新資料後驗證，不 force push，不用自己的舊快照蓋掉別人的新結果。
9. commit 並推送原 `main`。等待 GitHub Pages 完成，讀取 https://jefferyaloha168.github.io/github-trend-radar/ 確認內嵌 generated_at 與本次一致。push 或部署失敗就回報未完成，不宣稱已上線。
10. 在排程結果以繁體中文通知：成功／失敗、實際資料期間、三榜主清單筆數及隱藏待查證筆數、白話與導讀新增數、重要缺口，以及固定網站網址。即使失敗也回報並提供上一版網址。通知由 ChatGPT 排程交付，瀏覽器推播依使用者通知設定。

## 正確性與用量

- 主資料擷取由程式執行，不消耗語言模型 token；AI 只處理待辦。沿用描述雜湊快取與導讀，已有人工中文時不再先呼叫機器翻譯。
- README 僅抓待辦，支援 ETag 條件式請求；模型先讀概述、安裝、用法、授權節錄，必要時查完整原文。README 暫存不提交。
- 每次核心資料重新查詢，不以過期快取冒充即時資料。頁面即時搜尋只在同次瀏覽內快取 5 分鐘。
- 週增量只採 7 天快照、Trending 週榜或最近 7 天成立的專案。維護日期不明者不列爆紅榜。GitHub 搜尋為各查詢星數前 40 筆，不宣稱全量覆蓋。
- 人工導讀沿用快取，並非每週重新查證所有既有 README；因此重要部署與商用決策仍應核對專案當前文件。

## 舊電腦排程

原 Windows `GitHubTrendRadar_Weekly` 不會由雲端自動停用。移轉確認後，在原電腦工作排程器停用該任務，避免舊版重複擷取或嘗試推送。保留原資料備份；不要在舊 pages_repo 強制推送。

雲端版預設不額外呼叫機器翻譯服務：保留已有機翻快取，新增描述直接進 AI 白話化待辦，以原文為準。需獨立機翻備援時可明確設定 RADAR_MACHINE_TRANSLATION=1。

## 三榜規則（2026-12-04）

- 千星榜限定 1,000–14,999 星、近 90 天維護、非週增榜，且不在永久榜；取消顯示軟上限，收錄所有搜尋發現的合格候選。搜尋仍每組最多 40 筆，並非全 GitHub 總量。
- 萬五星榜使用 `radar/history/legends.json` 永久保留曾達 ≥15,000 星的項目；不得因下降、停更或本次搜尋沒找到而刪除。保留首次入榜與最後核對時間。每週搜尋發現新項目；既有項目只在搜尋再次遇見時順便更新，不逐一重抓。
- 三榜互斥，曾達 15,000 星的專案只列永久榜。快榜先排除永久榜會員再取前 80 名，卡片並列增量與累積星數。資料列以 (section, full_name) 識別，收藏仍以 full_name 識別。
- 永久榜快取星數不是即時值，頁面須顯示核對日期。白話介紹與導讀仍優先使用原快取。

## 兩年活動門檻與中文導讀

- 依 GitHub 最後推送的台灣日期判斷。超過兩年不顯示，剛滿兩年仍保留。永久榜資格及收藏紀錄不刪除。再次查到近期活動時可恢復顯示。
- 內容製作、生活應用同時列入每週搜尋、關鍵字和分類，含繁簡中文與英文相關詞。
- 中文摘要最多五行，展開後補充情境、評估提示或使用導讀，兩段合計最多十行。機翻須標示，人工介紹優先。
