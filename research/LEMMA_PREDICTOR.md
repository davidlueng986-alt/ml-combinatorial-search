# Training Lemma Success, Cost and Utility Predictors

更新：2026-11-29（Asia/Taipei）。狀態：可實作的訓練規格；尚未蒐集本專案訓練集、訓練權重或重現相關論文。

## 需要學習的目標

給定候選形式引理 L、前提／imports Γ、prover 版本與配置 P、決策當時可見的歷史 h，以及接下來的預算 B：

**p_θ(B | L, Γ, P, h) = Pr(在接下來 B 內完成有效證明)。**

模型至少區分下列任務：

| 預測 | 作用 | 不等同於 |
|---|---|---|
| Success | 嘗試前選擇引理；嘗試中決定繼續、換工具或停止 | 命題的數學真值 |
| Cost | 預測生成、嘗試、驗證及整合的資源代價 | 只數 LLM tokens |
| Downstream utility | 已證引理對當前 solver／已有引理集合的邊際收益 | 可證明性、引用頻率或出現在最終證書中 |

原題 I、已選引理集合 S、solver／encoding／checkpoint A 應進入 utility 模型。相同 lemma 在不同工具與不同 S 下可以有不同甚至負的效用。

## 已核實的相關工作

1. **Optimizing the Cost-Quality Tradeoff of Agentic Theorem Provers in Lean（2026）**：訓練 logistic regression，用失敗軌跡預測下一次證明嘗試成功率；成本估計及 routing 決定繼續或換分解。官方 repo 提供 quality-estimator 訓練流程。其成本主要基於生成計算、忽略 Lean 編譯成本，本專案需擴展為完整求解與驗證成本。[1]
2. **HyperTree Proof Search（2022）**：訓練 goal critic，利用已解／invalid／搜尋值作監督；這是 proof-state value 的先例，不自動等於本規格的預算條件校準機率。[2]
3. **DT-Solver（2023）**：proof-level value 引導動態 proof search 預算，提供利用軌跡而非只有單一狀態的參考。[3]
4. **Lemmas: Generation, Selection, Application（2023）**：對 conjecture、lemma、axioms 預測 utility，並研究加 lemma 後重新證明的推理成本；場景是 condensed detachment ATP。[4]

因此不能把「首次訓練 lemma success prediction」當作新穎性主張。候選貢獻在於：測試期生成、預算條件成功／成本預測、實際 solver utility、可驗證編碼及非同步運行的有效結合。

## 第一版模型與擴展

### S0：小模型基線

從 proof attempt logs 抽取當時可見特徵：目標／前提大小、運算與量詞型態、subgoal 數、失敗次數、錯誤類型多樣性、嘗試相似性、已用預算、prover／tactic 設定。

比較 logistic regression 和小型樹模型，先檢查是否校準、是否能改善實際資源分配。這是可真正訓練的 predictor，不要求先訓練新的基礎模型。不要預設資料足夠支持大型模型。

### S1：形式敘述 encoder＋多個預測 head

在 S0 基礎上加入 Lean AST／token、local context／imports、solver 結構特徵的 encoder。可使用已訓練 formal-math encoder 加小型 heads／adapter，或由資料量支持的小型 GNN；模型選擇由 learning curves 決定。

輸出可為：

- 多預算 success curve；
- time-to-proof／resource-cost 分布；
- 目前 solver 的 utility 或 utility ranking。

共享 encoder 與獨立模型均需消融。Success 和 utility 的資料／標籤不同，不能將兩者用同一「good lemma」標籤混合。

### 測試期更新

凍結起始權重及更新規則，使用當前實例合法 attempts 做校準、latent／adapter 更新；保留 uncertainty 與少量探索。盲測確認重跑重設 instance-specific 狀態。

證明能力提升或 prover 改版會改變標籤分布，必須記錄版本並重新校準；跨 prover 遷移需單獨評估。

## 訓練資料

每筆 proof-attempt 紀錄至少包含：

- 原問題／family／生成模板 ID、lemma ID、正規化敘述及 context hash。
- imports、已證引理依賴、分支假設與作用域。
- prover／模型／工具版本、配置、seed。
- 決策時間前可見的 history、proof state 與已用資源。
- 本次允許預算、實際 elapsed／CPU／GPU 成本。
- 結果：verified proof、完整預算 timeout、early stop、語法／型別錯誤、反例、工具故障。
- 證據及 Lean 驗證依賴；成功後才出現的 proof 特徵不能回填作嘗試前輸入。

候選來自本專案生成器、結構模板、已證引理擾動和真實求解軌跡。必須保留失敗；只訓練漂亮的已知 theorem 證明會偏離測試期分布。用較小的相關問題與可重現硬實例建立梯度，不把未解目標的答案當標籤。

## Timeout 與標籤

| 觀察 | 對預測任務的處理 |
|---|---|
| 在 B 內驗證完成 | 「B 內成功」標為 1 |
| 確實跑滿 B 仍未完成 | 「B 內成功」可標為 0；不表示命題為假 |
| router 在 t < B 提早停止 | 不能標成在 B 內失敗；僅觀察到 t 前未成功 |
| 預測完整 time-to-proof 分布 | timeout／early stop 是 right-censored observations，並記錄停止機制 |
| 找到有效反例 | 說明該命題在對應前提下不成立，與未證出的情況分開 |
| 工具／硬件故障 | 單獨標示，不偷換成命題難度標籤 |

可用離散時間 hazard 模型，令成功機率隨預算累積。已成功樣本提供事件位置；censored 樣本只提供觀察區間內未成功的資訊。模型驅動 early stopping 會產生選擇偏差，需保留隨機探索／固定預算審核組，記錄選擇機率，並在完整預算 held-out attempts 上檢查校準。這是建模提案，尚無本專案實驗證明其優於簡單 classifier。

## Utility 標籤：配對干預實驗

對相同問題、相容 checkpoint、solver 配置、原有 lemma 集合及配對 seeds：

1. 執行沒有新 lemma 的路徑。
2. 執行加入已證 lemma 的路徑。
3. 記錄下游 solve＋final verification 的成本差，並另計產生、證明嘗試與整合成本。
4. 包含負效用與重複／互補 lemma；不可只蒐集成功案例。
5. 未完成者保存 censored outcome／可證界；不能將 timeout 當完成時間。

短預算 probe、propagation 或 proof-size 可當便宜 proxy，但須驗證其與完整 time-to-certificate 的關係。最終要求仍是原題的實際結果。

## 如何用模型分配計算

候選動作 a 包含選哪條 lemma、用哪個 prover、給多少預算、是否繼續及何時停止。

可研究的預期淨收益：

V̂(a) = p̂_success(a) × Ê(下游可節省成本 | success, I, S, A) − Ê(本動作所有嘗試與整合成本)。

成本須包含失敗嘗試並避免重複計數。這個期望用於排程，不是剪枝正確性或最壞時間保障；最壞時間仍由 fallback 預算／進度契約提供。

只最大化 success rate 容易偏向 trivial lemmas。應以原問題總效益為主，同時為高不確定、可能高價值的候選保留有限探索。

## 評估與第一批可交付成果

- 依原問題 family、模板與依賴來源分割資料；同題 seeds、變量改名及同構變體不得跨 split 洩漏。
- 衡量 Brier／log loss、校準曲線、不同預算及 prover 的表現、ranking utility。
- 系統比較固定預算、規則排序、success-only、utility-only、joint predictor、joint＋TTO。
- 主指標是同總資源下的原題 solved-rate／time-to-certificate；不是 classifier accuracy。
- 對所有盲測案例保留結果，維持 ≥10^5 最佳可重現加速目標；先證明 predictor 有正的淨收益。

首批交付應依序包含：真實 attempt dataset、S0 訓練與校準結果、配對 utility dataset、joint routing 的凍結盲測重跑。當前狀態是規格完成，以上成果均尚未產生。

## 來源

[1] Rögnvaldsson et al., [論文 v3](https://arxiv.org/html/2606.04883v3)、[官方程式庫](https://github.com/eth-sri/optimizing-lean-agents), 2026。  
[2] Lample et al., [HyperTree Proof Search for Neural Theorem Proving](https://arxiv.org/html/2205.11491v1), 2022。  
[3] Wang et al., [DT-Solver](https://aclanthology.org/2023.acl-long.706/), ACL 2023。  
[4] Rawson et al., [Lemmas: Generation, Selection, Application](https://arxiv.org/html/2303.05854v2), TABLEAUX 2023。
