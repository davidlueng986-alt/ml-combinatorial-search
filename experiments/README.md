# Experiments

第一輪 CPU 盲測和 GitHub Actions 獨立重跑已完成。[逐題數據、證據與重跑方式](results/2026-12-04/REPORT.md)

本目錄保存完整原題求解成果及其支撐資料。研究取向見 [Research Philosophy](../AGENTS.md)，當前最看好的方向見 [TTO](../research/TTO.md) 與 [Auto-Lemma](../research/AUTO_LEMMA.md)。

方向的 screening 依靠研究投入前的技術直覺。選中方向後，工作直接對準完整方法、原題證據與端到端改善，追求盲測獨立重跑最佳可重現加速 ≥10^5，並繼續向上。

## 完整成果所包含的工作

結構性 Auto-Lemma 連接命題生成、Success／Cost／Utility 學習、證明、編碼與原題求解。表示發現與生成式構造則把新結構連到精確工具和完整答案。資料集、權重、軌跡、引理與證書隨完整方法一同保存。

非同步與 fallback 支撐這些方法運行；相關量測方法見 [Evaluation](../research/EVALUATION.md) 和 [架構文件](../research/ASYNC_FALLBACK.md)。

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
