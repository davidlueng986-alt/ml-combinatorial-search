# Research Instructions

## Mission

本專案以 Machine Learning 大幅降低精確組合求解成本為主目標。保留兩條初步路線：廣義 Test-Time Optimization，以及測試期 Auto-Lemma Generation＋Lemma Success／Utility Prediction＋Lean 4 最終驗證＋SAT／其他工具整合。

## Working Principles

1. 先讀 README、兩條研究路線、Evaluation 及相關實驗紀錄，再提出或修改方法。所有路線均可依證據更新，不能把初步想法寫成已取得成果。
2. 研究進展以可重現的求解效率、有效結構發現及原題完整證據衡量。無關引理、檔案數、提交數或僅增加計算量，不代表達成目標。
3. 對照強 baseline、相同硬件與計算預算，保留負結果；完整計算 ML 與驗證開銷。
4. ML 分數只作搜尋／預算指引。用於可靠剪枝的引理、cuts、對稱破除和編碼變換，必須完成對應證明義務；局部假設不得變成無條件全域事實。
5. 最終數學結果須在 Lean 4 中連接原題、編碼與證據。記錄工具版本、依賴及公理；不接受 sorry、未證自訂數學公理或跳過檢查。Native reflection 的信任依賴須明示。
6. 新文獻以 primary sources 核實。引用外部結果與本專案重現結果分開；開始前沿 benchmark 前重新確認題目狀態。
7. 每次實驗留下假說、配置、資料來源、seed、成本、結果、證據、限制及下一個有價值的行動。測試期適應與跨實例訓練須有清楚資料邊界。
8. 公開內容限於本專案資料；不把其他工作區的私人內容或憑證帶入 repo。大型產物放指定 Drive 工作區並記錄 checksum。
9. 本次建立研究框架。後續實作、付費資源與長期自動化依當時任務授權推進，不把此文件當作額外授權。
