# B. Test-Time Auto-Lemma Generation

狀態：初步研究設計，尚未實作或量測。

## 研究目標

在解一個新實例時，從其數學結構與搜尋軌跡產生引理；用 **Lemma Success Prediction** 及 **Lemma Utility Prediction** 分配證明預算；將已驗證引理接入 SAT／CP／MILP／其他工具，降低取得原題完整結果的總成本。

**引理生成發生在 test time。** 生成器與預測器可以離線預訓練，也可以根據同一實例的已驗證結果適應。模型可以是 LLM、GNN、專用評分器或混合架構。

## 為甚麼把它放在最優先

我的研究直覺是：高層結構引理能把一次發現轉成許多分支共用的知識，最有機會產生超越局部調參的幅度。因此直接朝「生成結構知識、證出、接入工具、完成原題」的完整結果推進。

生成器重點尋找計數關係、結構分類、可證分解、表示變換與有用的中間概念。Success predictor 學哪些命題有希望被證出；Utility predictor 學哪些命題能改變原題的搜尋難度。兩者共同支持高上限結構發現，資料與模型作為完整成果的一部分交付。

這個優先判斷來自機制上的直覺，沿用 [Research Philosophy](../AGENTS.md) 的選題取向。

## 三個互補的判斷

| 判斷 | 定義 | 用途 |
|---|---|---|
| **Validity／applicability** | 引理在目前前提下成立，且其假設在使用位置滿足 | 由形式證明或合適證書確立；模型分數不能代替 |
| **Success prediction** | 給定 prover、狀態與預算，證出引理的機率和成本 | 選擇先證哪條及投入多少預算；timeout 不等於命題為假 |
| **Utility prediction** | 已證引理對目前 solver 及目前引理集合的邊際效用 | 預測時間、搜尋工作或證明大小的改變；可證明不等於有用 |

候選預算分數：

V̂(L | I, S, b) = P̂(在預算 b 內證出 L) × Ê(下游求解及驗證成本節省 | 證出 L, I, S) − Ê(生成、證明嘗試、驗證及轉換成本)。

I 為原問題／當前狀態，S 為已選引理集合。成本需涵蓋失敗證明嘗試；量測時避免重複計入同一項驗證成本。這只是待研究的評分目標，最終以真實端到端結果判斷。

## 非同步整合要求

採用 [ASYNC_FALLBACK](ASYNC_FALLBACK.md) 的兩條搜尋路徑。GPU 生成與 success／utility prediction、Lean／證書驗證工作器，以及 CPU adaptive solver 各自前進。CPU 不等待某條候選被證出；有已驗證、編碼對應完成且適用的引理才在安全位置有界注入。

已證引理也可能增加傳播、記憶體或證書成本，因此不得注入受保護 baseline。候選、已驗證引理、最終證據分開排程，ML 候選洪流不能卡住 baseline 的最終驗證。基線只有在另一條路徑已完成原題所需驗證後才可停止。

utility 必須納入驗證、注入、傳播、證書大小與結果過期成本；將資料保存在佇列而沒有阻塞不代表它沒有消耗資源。目標仍是盲測獨立重跑最佳端到端加速 ≥10^5，追求更高。

## 測試期流程

1. **觀察：** 讀取約束圖、子目標、conflicts、unsat cores、局部反例、incumbent 與停滯模式。
2. **生成：** 提出計數界限、結構引理、蘊涵子句、no-good、有效 cuts、不變量或分解。
3. **排序：** 預測證明成功率、成本與邊際效用，分配預算；保留探索機會，避免只選容易的引理。
4. **取得證據：** 用 Lean 4、SAT 或其他合適工具尋找證明／證書；未證命題只可作探索提示。
5. **轉換並注入：** 驗證數學引理與 solver 約束的對應，保留前提及依賴，然後用於求解。
6. **測量與適應：** 比較有／無引理的受控執行，更新模型；記錄負效用、交互作用與冗餘。可停用拖慢 solver 的冗餘引理。
7. **完成原題：** 以 Lean 4 驗證原始敘述、編碼橋接及最終證據，保存可重現版本與證書。

可研究的子方向包括：proof-trace 引理挖掘、goal-conditioned conjecturing、counterexample-guided refinement、實例特定界限、可遷移的結構定理，以及對已證引理的組合／泛化。

## Solver 與 Lean 4 的整合

| 工具／變換 | 證明義務 |
|---|---|
| **SAT 蘊涵引理** | 證明 F 蘊涵 L，例如取得 F ∧ ¬L 的 UNSAT 證書並驗證；局部引理必須保留分支假設 |
| **CP propagation／nogood** | 證明原始域與約束下推論成立；保留推論理由或可重放的證明 |
| **MILP cuts／bounds** | 證明 inequality／界限有效；最優值需要可行解與匹配界限，數值狀態訊息不是形式證明 |
| **SMT／代數／其他工具** | 輸出可檢查證據，或在 Lean 中重建推理；不能只信任工具回傳 success |
| **Symmetry breaking** | 證明軌道代表覆蓋與必要的 witness 重建；保存可滿足性不等於原式蘊涵所有新增限制 |
| **Encoding／分解** | 證明原題與編碼的所需對應，以及分支／子問題覆蓋 |
| **最終 Lean 4 驗證** | 結論精確對應原題；依賴已驗證的引理、編碼與 solver 證據 |

SAT 的 witness 可以逐項檢查；UNSAT／不存在性需完整證明，不能丟掉低分分支後把搜尋失敗當成反證。近似解與「尚未找到」須分開標記。

### 驗證依賴

固定 Lean／mathlib／solver 版本，記錄最終定理的 `#print axioms`。不接受 `sorry`、未證的自訂數學公理、替換原題的額外假設或跳過 kernel 檢查。

官方文件已有 Bool／BitVec 經 SAT、LRAT 再接回 Lean 的 `bv_decide`／`bv_check` 路徑；這不代表任意大型 SAT、CP 或 MILP 編碼已自動完成橋接。API 文件亦記載 compiled reflection 的 compiler 信任依賴。實作時須核實所固定版本的行為；若使用 native reflection，明示 trusted computing base，不能稱作純 kernel replay。[4]

## Utility 標籤與實驗

對同一實例／相容 checkpoint 進行配對比較，控制 seed、硬件、solver 配置及已有引理集合。記錄新增引理前後的原題求解成本；不要只用「出現在證明中」或「容易被證出」代替真實效用。

超時屬 censored outcome，可用固定預算成功率和 time-to-certificate 衡量；不能把未觀察到的完成時間填成 timeout 值來偽造精確收益。多引理的價值可能互補或重複，需條件化於 S，並做整組消融。

對照組：原 solver、傳統預處理／cuts、生成但不做 learned ranking、只加 success predictor、只加 utility predictor、完整系統、完整系統＋TTO。各組均包含相應生成和驗證開銷。

## 訓練 Lemma Success／Cost／Utility Predictor

這是核心實作項，詳細模型、資料、timeout 標籤與評估見 [LEMMA_PREDICTOR](LEMMA_PREDICTOR.md)。成功預測的目標是「指定 prover 在剩餘預算內證出這條引理」，不是判定數學真值；utility 則是對原問題求解的邊際效益。

已有直接先例：2026 的 Lean agent routing 工作以失敗軌跡特徵訓練 logistic regression，預測下一次證明嘗試的成功率，並估計成本。[5] 本專案將此延伸到形式命題、預算、工具狀態與 solver 實際效用，是否有新穎性及優勢須實驗確認。

### 潛力評估

最有價值的目標是：可以用相對簡潔的結構推理證出，並在大量後續分支重用的引理。其生成、證明、轉換與驗證成本必須低於省掉的工作。

已證的蘊涵引理不改變合法解集合；它能透過傳播與推理重用減少搜尋。若證明新引理本身與原題同樣困難，就只是搬移成本。同一證明系統中，所有 lemma 子證明都要計入完整證據，不能靠重新命名規避證明大小或時間限制。

使用 Lean 中的高層計數／代數論證、合法輔助定義或更好的表示，可能帶來不同的推理效率；編碼與證書橋接仍是必要工作。這是高上限研究假說，尚非已證明的通用數量級突破。

## 已有工作與本專案問題

- Rawson et al. 已研究學習式 lemma utility、生成與選擇；實驗場景為 condensed detachment ATP。[1]
- LeanConjecturer 研究 Lean 4 命題生成；Conjecturing-Proving Loop 研究以已有形式證明作 context 的迭代生成與證明。[2][3]
- 本專案待驗證的是：**測試期引理生成＋預算分配＋精確工具整合，是否能對困難組合問題帶來可重現的端到端數量級加速？**

這些先例支持組件設計，但本專案的新穎性及效果仍須經更完整文獻比較和實驗確認。

## 參考

[1] Rawson et al., [Lemmas: Generation, Selection, Application](https://arxiv.org/abs/2303.05854), TABLEAUX 2023.  
[2] Onda et al., [LeanConjecturer](https://arxiv.org/abs/2506.22005), 2025.  
[3] Kasaura et al., [Discovering New Theorems via LLMs with In-Context Proof Learning in Lean](https://arxiv.org/abs/2509.14274), 2025；查閱版本 v4（2026）。  
[4] Lean 官方：[BVDecide](https://lean-lang.org/doc/api/Lean/Elab/Tactic/BVDecide.html)、[Validating a Lean Proof](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)。

[5] Rögnvaldsson et al., [Optimizing the Cost-Quality Tradeoff of Agentic Theorem Provers in Lean](https://arxiv.org/html/2606.04883v3), 2026；[官方程式庫](https://github.com/eth-sri/optimizing-lean-agents)。
