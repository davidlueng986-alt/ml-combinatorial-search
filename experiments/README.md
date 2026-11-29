# Experiments

目前狀態：**尚未執行實驗，尚無 benchmark 結果。**

本目錄用於後續可重現實驗。主要成果目標已提升為：盲測獨立重跑的最佳可重現端到端加速 ≥10^5，並追求更高。完整成本與證據要求見 [Evaluation](../research/EVALUATION.md)。

## 首批候選實驗

| 編號 | 假說 | 必要對照 |
|---|---|---|
| A-01 | 當前實例的 policy／小型模型適應能節省總求解成本 | 強 solver、frozen model、同預算非 ML 搜尋 |
| B-01 | 測試期生成且已驗證的新引理能改善原題求解 | 原 solver、傳統預處理、相同成本下的引理生成 |
| B-02 | Success／Utility Prediction 能把證明預算投向更有價值的引理 | 隨機／規則排序、單一 predictor、完整 predictor |
| AB-01 | TTO 與已驗證引理互相促進 | A-only、B-only、A＋B，同預算 |

這些是候選方向，不代表已選定首個資料集、模型、工具版本或資源配置。

## 先驗收架構，再報盲測成果

| 編號 | 情境／問題 | 驗收內容 |
|---|---|---|
| SYS-01 | GPU 無回覆、延遲、故障、模型冷啟動 | CPU 不等推論；A 使用傳統規則；B 持續運行 |
| SYS-02 | 有界佇列滿載、過期或錯作用域結果 | 無背壓等待，拒絕不適用建議與剪枝 |
| SYS-03 | 錯誤策略、大量有效但無用引理 | A 的退步不改變 B；量測驗證／傳播成本 |
| SYS-04 | B 單獨執行 vs B 與 ML 並行 | 檢查資源干擾、原題最終驗證與回傳延遲 |
| SYS-05 | 相同全部資源的傳統 portfolio | 分離 ML 效益與額外資源效益 |
| BLIND-01 | 凍結版本、封存資料、乾淨獨立重跑 | 最佳可重現 ≥10^5 目標、全體分布、失敗及退步、完整證據 |

上述均未執行。不得把設計驗收清單稱為已通過測試。

## TTO 機制及 Predictor 訓練候選

| 編號 | 第一個可檢驗問題 | 主要產物 |
|---|---|---|
| TTO-C01 | 學習 destroy／partial construction 是否優於同預算規則／隨機修復？ | Witness 成功率與完整成本 |
| TTO-D01 | 學習分解是否降低總工作量，而非只改善並行排程？ | Cubes、覆蓋證據、CPU／GPU 工作量 |
| TTO-S01 | 已驗證結構變換是否抵銷生成與證明成本？ | Lemma／encoding bridge 與配對 solver 結果 |
| PRED-S0 | 小型 success model 能否預測指定預算內的證明成功？ | 真實 attempts、模型、校準及 held-out 結果 |
| PRED-U0 | Utility predictor 是否找到正的邊際求解收益？ | 配對干預資料與負效用紀錄 |
| PRED-J0 | Joint success＋cost＋utility routing 是否改善原題成本？ | 消融與凍結盲測重跑 |
| SYS-BOUND | 有限投機／份額保留的資源契約能否執行？ | Deadline、服務缺口、切換與交付開銷 |

所有項目均為待執行規格，沒有訓練完成或實測加速的主張。

## 每次實驗紀錄

- Experiment ID、日期、研究假說、對照組。
- 精確問題／資料來源、實例 checksum、train／test 邊界。
- Git commit、模型／權重版本、solver／Lean 版本。
- 硬件、seed、總預算、停止規則、TTO 可使用的回饋。
- 盲測封存／版本凍結紀錄、獨立重跑環境、適應狀態重設及污染檢查。
- 受保護／同總資源模式、baseline 資源配額、CPU 因 GPU 等待的停頓、queue／快照／注入成本。
- B 獨立與並行的時間、競賽輸掉路徑及回傳後清理的資源消耗。
- 執行與重現命令。
- Wall time、CPU／GPU 時間、記憶體、訓練及所有線上成本。
- 結果：verified SAT／UNSAT／optimum、timeout 或 partial。
- 原題形式化、引理、證書、Lean 驗證紀錄與依賴。
- 與 baseline 的差異、負結果、剩餘不確定性、下一步。

大型資料、模型與證書可保存至 [Drive experiments](https://drive.google.com/drive/folders/1_t2mKUF3vAXm6MfYVfrLqTDRnK6X7_El)，在 repo 留下路徑、版本與 checksum。
