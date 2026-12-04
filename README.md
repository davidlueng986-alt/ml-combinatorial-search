# ML Combinatorial Search

**Machine learning for exact combinatorial solving: target ≥100,000× best-case end-to-end speedup, independently rerun on blind data.**

建立日期：2026-11-29（Asia/Taipei）  
狀態：CaDiCaL、非同步奇偶引理、Lean 4 重播、三頭模型，以及 Z3／CP-SAT 的有限片段已實作。[首輪逐題結果](experiments/results/2026-12-04/REPORT.md) · [遮蔽奇偶式與 Kissat 對照](experiments/results/2026-12-04/GUARDED.md)

## 執行 CaDiCaL 求解器

Linux、C++17、Python 3.12、Lean 4.19 與基本構建工具。`lean-toolchain` 固定 Lean 版本，`scripts/build.sh` 固定 CaDiCaL 原始碼和核驗器。CUDA 選用環境中已安裝的 PyTorch。

```bash
python -m pip install -r requirements.txt
bash scripts/build.sh
python -m mlcs solve --backend cadical --mode learned --input instance.cnf --evidence runs/learned
python -m mlcs verify --input instance.cnf --evidence runs/learned
```

`--mode baseline` 執行純 CaDiCaL，`gauss` 加上獨立的經典 GF(2) 消元，`rule` 使用與 ML 相同的提案機制和規則排序，`frozen` 使用凍結權重，`learned` 使用實例內的查證回饋。GPU 在 `learned --device cuda` 中計算活躍奇偶圖的兩兩交集和三頭模型的分數。原版 CaDiCaL 由獨立 CPU 程序運行。增強通道透過 IPASIR-UP 接收已經 Lean 核對的子句，兩邊以第一個通過完整證據重播的答案結束。

SAT 證據包含原 CNF 上的一組完整變量值。UNSAT 證據可以是原 CNF 的 LRAT、經過引理重播再附 LRAT，或有證據的空奇偶式。`certificate.json` 保存原輸入和證據 SHA-256，`result.json` 保存勝出通道、CPU/GPU 工作和錯誤。Lean 證明核對器的 soundness，執行以同源編譯出的核對器重播資料。

`--recover-parity` 會從原 CNF 搜尋被條件子句遮蔽的奇偶關係。例如 `(C ∨ g) ∧ (C ∨ ¬g)` 一次推出所有分支共用的 `C`。候選由活躍軌跡排序，缺少的 parity blocker 可用短 resolution 證明補足，隨後做 GF(2) 消元。每條 blocker 的兩個原始前提與消去的變量一同交給 Lean。經典 `gauss` 也可開啟同一恢復機制，量出模型排序的邊際效果。隨附 [擴充權重](models/guarded-parity.json)。

```bash
python -m unittest discover -s tests -v
python -m experiments.train --out runs/training --cases 40 --jobs 4
python -m experiments.benchmark --inputs experiments/blind --out runs/benchmark \
  --weights models/parity.json --timeout 6 --modes baseline gauss rule learned frozen
```

現有權重從 40 題真實求解軌跡的 440 個提案訓練，其中 200 個有配對完成時間。成本標籤來自 Lean 重播，效用標籤比較同 seed、有無預先匯入引理的完整 CPU 執行。現階段配對位置是求解開始處。[模型權重](models/parity.json) · [訓練紀錄](experiments/results/2026-12-04/training.json)

## 執行 Z3 和 CP-SAT

```bash
python -m mlcs solve --backend z3 --mode learned --input model.smt2 --evidence runs/z3
python -m mlcs verify --backend z3 --input model.smt2 --evidence runs/z3
python -m mlcs solve --backend cpsat --mode learned --input model.pb --evidence runs/cpsat
python -m mlcs verify --backend cpsat --input model.pb --evidence runs/cpsat
```

Z3 接受單一靜態 SMT-LIB Bool／BitVec 查詢。已支援布林運算、等式、if-then-else、常用位元運算、加減乘、拼接、截取、擴展、位移和有符號／無符號比較。CP-SAT 接受二進制 `CpModelProto`，可用 `model.proto.SerializeToString()` 匯出。支援每變量最多 32 個整數值、布林關係、有界線性約束、支援 reification 的約束及整數線性目標。線性約束用有限狀態決策圖，最多展開 65,536 個狀態。CP 最佳值以 protobuf 內部最小化的整數目標表示，輸出 `raw_objective`，顯示值依 protobuf 的 offset 和 scaling。

兩個後端保留獨立的原生 CPU 通道。增強 Z3 在 check 之間加入引理，增強 CP-SAT 將已核對的子句加到獨立模型後重啟搜尋。CPU 的原生通道和 CaDiCaL 的 CNF 通道同時競賽。Lean 核對有限編碼的 CNF 證據，原始 SMT-LIB／CP-SAT 到 CNF 的 Python 轉譯是信任邊界。SAT witness 另回到原約束核對。CP-SAT 的 `OPTIMAL` 需要完整可行 witness 和更優目標的反證，預算不足時可回傳 `FEASIBLE`。

[可重播的 Z3／CP-SAT 證據及命令](experiments/results/2026-12-04/typed-evidence/README.md)


## 核心目標

以 **Machine Learning 為核心**，學習問題結構、搜尋策略與可驗證的數學知識，在不依賴頂級超算的前提下，將 SAT／CP／MILP 等精確求解工具解決困難組合問題所需的**總計算成本壓低數個數量級**。

**主要成果目標：在事先封存的盲測資料集上，由凍結的程式與模型完成獨立重跑，最佳可重現結果至少取得 10^5 倍（100,000×，五個數量級）端到端加速，並追求更高。** 最佳結果按預先定義的多次重跑統計衡量，不能挑最快 seed；整個資料集的分布、成功率及退步案例同時公開。10^5 是研究目標，尚非實驗結果。

研究亦追求總計算工作下降，以及跨問題、跨工具的遷移能力。Ramsey 和 MOLS 用作 benchmark。

長期願景是在有結構的問題族上取得逼近多項式的實際 scaling；數量級加速本身不構成最壞情況複雜度變為多項式的證明。

## 研究取向：先憑直覺選高上限方法

研究直接朝完整原題結果推進。選題時，憑技術直覺判斷一個想法能否消除整類搜尋、改變有效維度，或帶來全新的求解方式；不以容易完成的原型作優先依據。

若從機制上看，連十倍改善的想像空間都薄弱，就暫時放下，把精力投入有理由期待數個數量級的方向。這是動手前的直覺 screening；十倍在此表達選題尺度，最終志向仍是 ≥10^5。

完整 philosophy 見 [AGENTS.md](AGENTS.md)。

## ML 的數學目標（研究入口）

**研究的工作，就是用 Machine Learning 實現能消除大量組合搜尋的數學狀態。** [ML Objectives：直觀數學目標](research/ML_OBJECTIVES.md) 是核心研究入口：減少有效自由度與取值、整片排除失敗情況、合併等價狀態、消除全局耦合、提高完整答案出現機率、發現短完成路徑、重用昂貴知識，以及用全局數學理由直接完成原題。TTO 與 Auto-Lemma 是初步想法；模型與方法從這些數學目標反向探索。

## 先描述希望出現的狀態

[效率目標情景地圖：10 類、50 種狀態](research/EFFICIENCY_SCENARIOS.md) 逐項描述原本的困難、希望出現的狀態與會消失的工作，涵蓋找解、證明不存在、確定最優值及完整證據。

這些情景的數學內容見 [效率目標的命題與證明](research/EFFICIENCY_PROOFS.md)：以 17 組條件性命題，推導自由度、等價類、分解、失敗覆蓋、成功率、引理重用與完整成本的關係，並逐項對照全部 50 個情景。文件包含證明與數量級算例；尚未進行 solver 實驗或 Lean 4 形式化驗證。

研究的 what 已由目標地圖及數學證明刻畫；接下來的核心工作是用 ML 實現這些狀態，發現並利用真正能降低完整求解成本的結構。

## 兩個初步想法

| 路線 | 核心問題 | 文件 |
|---|---|---|
| **A. Test-Time Optimization（TTO）** | 能否在求解當前實例時，優化模型、候選解、搜尋控制、求解器配置及表示，直接省下數個數量級的工作？ | [TTO：15 類候選方法](research/TTO.md) |
| **B. Test-Time Auto-Lemma Generation** | 能否動態產生真正有用的引理，結合 Lemma Success／Utility Prediction、Lean 4 最終驗證與 SAT／CP／MILP／其他工具，壓縮後續搜尋？ | [Auto-Lemma 研究路線](research/AUTO_LEMMA.md) |

兩條路線目前並列、可以組合。Auto-Lemma Generation 應發生在 **test time**；生成器及預測器可以預訓練，也可以利用當前實例的已驗證回饋繼續適應。模型形式不限於 LLM，可研究 GNN、專用 policy／value model、可微模型或混合架構。

## 必要架構：Fallback 與非同步異構流水線

1. **傳統搜尋持續前進。** ML 輔助搜尋的每次決策都有傳統 heuristic；GPU 結果未就緒、不適用或超過整合預算時立即 fallback。主搜尋不等待推論、模型載入、引理驗證或佇列空間。
2. **保護完整 SOTA baseline。** 若要提供接近不退步的完成時間保障，保留一條自開始便運行、完全不被 ML 修改的 baseline，與 adaptive lane 競賽；兩者先完成原題所需驗證者回傳。
3. **明確保障前提。** 切回 VSIDS／lookahead 不會復原已被 ML 改變的搜尋歷程。受保護 baseline 的 CPU、記憶體、頻寬、I/O 及驗證資源必須有保障，才能推導 T_system ≤ T_baseline + ε_resource + δ_delivery。非同步不自動代表零資源干擾。
4. **額外成本完整入帳。** 保護 baseline 的 wall-time 與整體 CPU／GPU 工作量分開衡量；同時比較相同總資源下的強傳統 solver／portfolio。

詳見 [非同步架構與 fallback 保證](research/ASYNC_FALLBACK.md)：已補入有限投機的 T ≤ T_B + τ + h、有效服務份額的 T ≤ T_B/q + L + d，以及受保護並行的條件界。這些是明確假設下的推導與設計要求，尚未完成實機驗收。

## 當前最看好的研究方向

1. **Test-Time 結構性 Auto-Lemma：** 讓模型發現能在大量分支重用的計數關係、不變量、分類或分解，把高層數學知識變成 solver 的搜尋捷徑。
2. **ML 發現新表示與抽象：** 讓模型改變原題的描述方式，尋找低維參數、對稱代表、可分解結構與更有力的中間概念。
3. **生成式構造機制：** 讓模型學習構造規律、組合方式或生成程序，test time 搜尋這些結構，再用精確工具完成與驗證原題。
4. **真正降低維度的 backdoor：** 聚焦少數決策能解除全域耦合的情況；一般 cubing 排程與啟發式調參暫居次要位置。

Latent search、adapter、分支評分和工程優化按它們對上述主線的幫助使用。[Lemma Success／Cost／Utility Predictor](research/LEMMA_PREDICTOR.md) 是 Auto-Lemma 主線的一部分，學習哪些命題值得投入、可能帶來甚麼結構收益。

這些仍是研究方向。現有實作覆蓋可重用的奇偶關係、證據重播與三頭路由。

## 成果判準

- **盲測門檻：** 最佳可重現端到端加速 ≥10^5，追求更高；凍結程式／模型／規則後獨立重跑。
- **效率：** 計入適應、推論、生成、證明、轉換、求解及最終驗證成本；訓練與資料成本另行完整披露並報告攤銷假設。
- **數學正確性：** 最終結果以 Lean 4 驗證，對應原始數學敘述及其求解器編碼；可行構造與不存在性證明分開處理。
- **ML 的貢獻：** 對照強傳統方法、同預算非 ML 搜尋，以及關閉適應／生成／預測器的消融。
- **泛化：** 從可重現的困難實例梯度進入前沿問題；跨尺寸、結構、問題族和求解器的能力分別測量。

完整指標與成本口徑見 [Evaluation](research/EVALUATION.md)。100,000× 仍是研究目標。

## 工作區

- **公開 GitHub：** https://github.com/davidlueng986-alt/ml-combinatorial-search
- **Google Drive：** https://drive.google.com/drive/folders/1muLFYAgIWiMGzsaPSSczK4UnAIGH-cSF
- [研究工作原則](AGENTS.md)
- [實驗入口與紀錄格式](experiments/README.md)
- [已核實的起始文獻](references/README.md)

GitHub 保存版本化研究文件及後續程式；Drive 保存研究文件副本，並可承接較大的資料、模型與實驗產物。本次修訂將相同研究文件同步至兩處；後續更新須記錄 commit／版本，未設定持續自動同步。

## 核心研究問題

**ML 能發現甚麼新的結構、表示或構造機制，讓困難原題的完整求解成本下降數個數量級？**

研究從最有突破感的機制出發，將生成、學習、精確工具與 Lean 證據一同做成完整結果。
