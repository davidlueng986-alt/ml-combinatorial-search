# A. Test-Time Optimization

狀態：初步研究方向；分類可組合、可擴充，並非互斥或窮盡所有未來方法。

當前討論的入口是 [效率目標情景地圖](EFFICIENCY_SCENARIOS.md)：先描述原題希望進入的狀態，再把本文件的方法候選對應過去。

## 定義與目標

在求解**當前數學實例**時，利用 ML 與求解器回饋，優化模型、候選解、搜尋策略、求解器配置或問題表示，使取得完整可驗證結果的總計算成本下降數個數量級。專案主要成果門檻已提升為：盲測資料集獨立重跑，最佳可重現端到端加速至少 10^5 倍，並追求更高。

本專案採廣義 TTO：求解期間對當前實例進行有回饋的優化。每項方法必須標示是否更新權重、更新甚麼，以及 ML 的作用；單純更多採樣或更多硬件另列對照。

Active Search 已有逐實例更新神經模型的先例；Efficient Active Search 研究只更新部分參數以降低適應成本。這些工作是方法起點，不能直接當作本專案已達成精確 SAT／CP／MILP 加速的證據。[1][2]

## 運行約束：CPU 永不等待 GPU

所有 TTO 方法均須接入 [非同步架構](ASYNC_FALLBACK.md)：模型更新、推論與大型資料處理在旁路工作器進行；CPU adaptive lane 只讀已就緒、仍適用的建議，否則立即使用傳統 heuristic。昂貴的 lookahead 也不能每次都與 ML 動作重複計算；優先維持輕量可用動作，需要 fallback 時才走原有傳統流程。

另保留不接受 ML 改動的 baseline，提供有資源前提的完成時間保障。非同步既不證明 ML 決策有益，也不消除快照、訊息及資源競爭的成本，這些都必須量測。

## 直覺上的研究優先序

我們直接選有機會改變有效搜尋結構的方向，朝完整原題結果推進。選題依靠技術直覺：若連十倍改善的空間都看不出，就先放下；主要投入能消掉整類搜尋、降低維度或發明新構造方式的想法。這是研究投入前的判斷，詳見 [Research Philosophy](../AGENTS.md)。

| 方向 | 最吸引人的機制 | 當前定位 |
|---|---|---|
| Test-Time 結構性 Auto-Lemma | 少量高層知識影響大量後續分支 | 最優先主線 |
| ML 發現新表示／抽象 | 改變座標、概念或分解，使難度集中到更小的結構 | 最優先主線 |
| 生成式構造程序 | 以規律、組合或程序直接產生有用結構 | 高優先構造主線 |
| 結構性 backdoor | 少數決策解除主要耦合，降低有效維度 | 有這種結構直覺時投入 |
| Latent／adapter／heuristic 調整 | 承載與適應上述機制 | 共用元件 |

這些方向的具體組合可隨 insight 改變。普通 solver 調參、逐步分支打分、單純增加採樣或改善排程，目前不作主要研究投注。

### 1. Test-Time Auto-Lemma：把結構知識變成搜尋捷徑

模型從原題及搜尋中的重複困難提出計數關係、不變量、局部結構分類、可證分解或新的中間概念。Lean 與精確工具完成推理和編碼橋接，讓 solver 在後續大量分支中重用這些知識。TTO 改善的是當前實例的結構假說、引理生成與組合方式。

吸引力在於一個簡潔的結構結果可能省去大量重複推導。簡化完整二元樹中，省去 17 層分支對應 2^17=131,072 的葉節點比例；這說明所追求的結構幅度，實際效果由完整求解體現。

蘊涵引理透過傳播與推理重用節省搜尋；對稱破除透過代表覆蓋減少重複。2026 的 verified graph generation 工作已有高層圖規格、CNF、對稱破除與 Lean 的橋接先例。[6] 本專案進一步研究由 ML 在 test time 發現有力結構。

### 2. ML 發現新表示、抽象與分解

讓模型處理「這個問題應該怎樣被表達」。候選包括低維參數化、輔助概念、結構分類、對稱代表、block 分解與代數表示。Test time 利用原題、反例與求解軌跡調整表示，精確工具在新表示中處理殘餘問題，並將結果連回原始敘述。

我看重的是：原本大量自由選擇，可能在正確的表示下變成少量結構參數；原本散落的限制，可能在某個中間概念下直接結合。這是本專案的研究構想。

### 3. 生成構造規律與程序

把搜尋對象提升為構造規律、元件組合、參數化家族或生成程序。模型學習如何產生全域結構，TTO 改進當前實例所用的構造機制，SAT／CP 負責補全、修復與精確求解。

Ramsey 類問題可探索圖的組合與鄰域結構；MOLS 類問題可探索 Latin 結構、符號變換與正交性之間的生成關係。精確 repair 可以是這個引擎的組件，主要研究問題是模型能否找到有力的構造規律。

Neural LNS 已有 destroy／repair 與神經約束啟發式結合的研究。[3] 這提供工具參考；我們的主要投注放在生成機制所帶來的結構提升。存在性成果以完整 witness 表達；不存在性成果則透過覆蓋原題的完整推理取得。

### 4. 找真正降低維度的 backdoor

模型尋找能解除主要耦合的少數決策，並根據當前實例的精確工具回饋改善選擇。若大小 k 的 strong backdoor 令所有殘餘問題進入可在多項式時間求解的類別，可得到 2^k 次殘餘求解的結構界；這是這條路線吸引人的理想形狀。

實用的 solver-dependent backdoor 與該理論對象不同。Learning Backdoors for MILPs 提供 GAT／對比學習的參考，[4] AlphaMapleSAT 的 deductive MCTS 提供非神經 cubing 參考。[5] 本專案關注由模型找出有效低維結構的部分。

### 共用適應層

候選形式是 π_θ(a | state, z)：θ 學跨實例知識，z 表達當前實例的結構或策略。Latent search、adapter、RL、演化與程式搜尋按主線需要組合使用。

COMPASS 提供 latent-conditioned policy 與 inference-time 搜尋先例；EAS 提供部分參數適應先例。[2][7] 在本專案中，它們承載高上限機制，選型取決於能否有效表達與更新我們想學的結構。

## 完整成果的共同架構

結構發現、引理生成與生成式構造共用原題表示、test-time 回饋和精確工具。Success／Cost／Utility 模型協助選擇有希望且有大效用的引理；Lean 4 把它們接回原題。

GPU 在非同步旁路工作，CPU 持續搜尋，fallback 保留傳統進度。研究交付是完整解答與可重現的端到端改善；資料、權重、分解和中間引理共同支撐這個結果。

## 15 類候選方法

| 類型 | 測試期優化對象 | 回饋與整合 | 待驗證問題 |
|---|---|---|---|
| **1. 模型權重適應：TTT／TTA** | 全模型、adapter、LoRA、小型決策頭 | 當前實例的衝突、合法軌跡及局部證據；更新 branching／repair model | 搜尋收益能否抵銷更新成本？ |
| **2. Online RL／bandit** | 動作策略、策略選擇器 | 子問題結果、界限改善、完成成本；選變量、重啟、修復或工具 | 延遲回饋下能否學到比固定策略更好的決策？ |
| **3. 潛在狀態與記憶優化** | latent vectors、soft prompts、實例內記憶 | 失敗模式及已驗證結構；固定權重、更新狀態 | 能否以更低成本取得適應收益？ |
| **4. 可微候選解／連續鬆弛** | assignment、圖或 Latin square 的連續表示 | 約束違反量、能量與 surrogate loss；離散化、修復後精確檢查 | 是否容易走向真正可行的離散解？ |
| **5. 神經局部搜尋與修復** | 鄰域、交換、重著色、破壞與修復操作 | 違反約束、修復結果；SAT／CP 解局部修復子問題 | 是否能跳出停滯並降低找到合法構造的成本？ |
| **6. 模型引導樹搜尋** | 分支／節點順序、value estimates、探索分配 | learned branching、best-first、beam、MCTS 類控制 | 是否減少達成完整結果的搜尋工作？ |
| **7. 分解與子問題分配** | 分割變量、cubes、粒度及排程 | 子問題難度與負載；精確 solver 處理分解 | 是否降低總工作量，而非只增加並行度？ |
| **8. 求解器配置與 portfolio** | solver 選擇、參數、restart、時間分配 | 實際求解回饋及切換成本 | 能否優於強配置及非 ML 自適應 portfolio？ |
| **9. 子句／約束與狀態管理** | learned clause 保留、檢索、傳播優先級 | 衝突參與、傳播收益及記憶體成本 | 能否改善資訊重用而不破壞原問題語義？ |
| **10. 表示與 encoding 優化** | SAT／CP／MILP 編碼、輔助變量及分解 | 編碼大小、傳播及證明成本；驗證轉換關係 | 是否找到更容易搜尋與證明的表示？ |
| **11. 結構與對稱性發現** | automorphism、等價類、不變量及 symmetry breaking | 精確結構檢查與形式證明後使用 | 可驗證的結構能否一次排除大量重複工作？ |
| **12. 引理／cut／nogood 生成** | 局部推論、有效不等式、可重用命題 | 生成、價值預測、證明、注入求解器 | 已證新知識是否真正縮短後續搜尋？ |
| **13. 演算法／啟發式程式合成** | 修復程序、搜尋規則、特徵及工具調度 | 受控子實驗、正確性與時間回饋 | 能否合成對當前結構有效的策略？ |
| **14. 驗證器回饋與自我修正** | 候選解、證明步驟、工具計畫 | 編譯錯誤、反例、未滿足約束及驗證錯誤 | 是否優於同成本獨立採樣或重試？ |
| **15. 動態計算預算配置** | 推論、適應、lemma proving、精確搜尋之間的預算 | 每項操作的邊際收益與成本 | 能否學會何時再優化、何時直接求解？ |

第 12 類與 [Auto-Lemma 路線](AUTO_LEMMA.md) 交叉；其他類型也可組合。分類描述的是研究空間，並不表示每一項都需要同時實作。

## 每項方法的五個描述維度

1. **優化對象：** 權重、實例狀態、候選解、策略、配置、表示。
2. **回饋來源：** 正式證明、精確檢查、solver trace、近似分數或模型自評。
3. **更新方法：** 梯度、RL、bandit、離散搜尋、演化、檢索、程式合成。
4. **適應尺度：** 步驟、子問題、完整實例，或明確授權並分開評估的跨實例累積。
5. **正確性角色：** 改變搜尋順序、提出待驗證候選，或憑證據縮減搜尋空間。

## 精確求解的必要連接

- 可微 loss 低或局部搜尋停滯，不代表可行解或 UNSAT。
- 有限 beam／啟發式搜尋沒有找到解，不能當成不存在證明；完整結論需要覆蓋或合法排除所有相關情況。
- 模型可管理已學習的冗餘資訊，但不能因「預測不重要」直接忽略原始約束。
- 編碼變換須保留適當語義；分解須覆蓋原問題；對稱破除須保留代表並支援 witness 重建。
- 需要一併測量適應、推論、求解及驗證時間；離線訓練另行報告。

## 完整成果的比較

比較強傳統 solver、同預算非 ML 搜尋、凍結模型、啟用 TTO，以及 TTO＋已驗證引理。對較大尺寸、不同結構與未見問題族分別評估。正式成本與 timeout 規則見 [Evaluation](EVALUATION.md)。

核心問題：**ML 能否在當前實例上發現新的結構、表示或構造機制，使原題完整求解成本下降數個數量級？**

## 參考

[1] Bello et al., [Neural Combinatorial Optimization with Reinforcement Learning](https://arxiv.org/abs/1611.09940), 2016／2017.  
[2] Hottung, Kwon, Tierney, [Efficient Active Search for Combinatorial Optimization Problems](https://arxiv.org/abs/2106.05126), ICLR 2022.  
來源範圍見 [起始文獻](../references/README.md)。

## 本次新增來源

[3] Xu et al., [Large Neighborhood Search meets Iterative Neural Constraint Heuristics](https://arxiv.org/abs/2603.20801), 2026。  
[4] Cai, Huang, Dilkina, [Learning Backdoors for Mixed Integer Linear Programs with Contrastive Learning](https://arxiv.org/abs/2401.10467), 2024。  
[5] Jha et al., [AlphaMapleSAT](https://arxiv.org/html/2401.13770v2), 查閱 v2（2026）。  
[6] Kirchweger, Manrique Merchan, Szeider, [Formally Verified Graph Generation with SAT Modulo Symmetries and Lean](https://repositum.tuwien.at/handle/20.500.12708/231739), IJCAR 2026。  
[7] Chalumeau et al., [COMPASS](https://papers.nips.cc/paper_files/paper/2023/hash/18d3a2f3068d6c669dcae19ceca1bc24-Abstract-Conference.html), NeurIPS 2023。
