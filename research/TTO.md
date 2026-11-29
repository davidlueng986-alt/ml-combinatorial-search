# A. Test-Time Optimization

狀態：初步研究方向；分類可組合、可擴充，並非互斥或窮盡所有未來方法。

## 定義與目標

在求解**當前數學實例**時，利用 ML 與求解器回饋，優化模型、候選解、搜尋策略、求解器配置或問題表示，使取得完整可驗證結果的總計算成本下降數個數量級。專案主要成果門檻已提升為：盲測資料集獨立重跑，最佳可重現端到端加速至少 10^5 倍，並追求更高。

本專案採廣義 TTO：求解期間對當前實例進行有回饋的優化。每項方法必須標示是否更新權重、更新甚麼，以及 ML 的作用；單純更多採樣或更多硬件另列對照。

Active Search 已有逐實例更新神經模型的先例；Efficient Active Search 研究只更新部分參數以降低適應成本。這些工作是方法起點，不能直接當作本專案已達成精確 SAT／CP／MILP 加速的證據。[1][2]

## 運行約束：CPU 永不等待 GPU

所有 TTO 方法均須接入 [非同步架構](ASYNC_FALLBACK.md)：模型更新、推論與大型資料處理在旁路工作器進行；CPU adaptive lane 只讀已就緒、仍適用的建議，否則立即使用傳統 heuristic。昂貴的 lookahead 也不能每次都與 ML 動作重複計算；優先維持輕量可用動作，需要 fallback 時才走原有傳統流程。

另保留不接受 ML 改動的 baseline，提供有資源前提的完成時間保障。非同步既不證明 ML 決策有益，也不消除快照、訊息及資源競爭的成本，這些都必須量測。

## 最值得先測的機制

下列優先序是本專案的研究判斷。文獻提供組件先例，尚不支持任何一項「容易」取得通用 10^5 倍端到端加速。

| 機制 | 大幅加速的可能來源 | 適用成果 |
|---|---|---|
| 神經部分構造＋SAT／CP 大鄰域修復 | 提高到達可行構造的機率，減少從頭重搜 | Witness／存在性；失敗不能當 UNSAT |
| Learned backdoor＋cubing | 找到少數關鍵決策，化解難子樹及重複工作 | SAT；完整覆蓋與證書下也可 UNSAT |
| 引理／表示／對稱的測試期結構變換 | 以可證結構減少整類搜尋或縮短證明 | 依相應證明義務支援兩種結論 |
| Latent search／小型 adapter | 低成本適應上述操作的選擇與參數 | 共用更新機制，效果來自所控制的操作 |

### 1. 學習部分構造，再用精確工具補全或修復

模型接收原始數學結構、目前候選及衝突資訊，選擇保留哪些部分、解除固定哪些格子／邊、採何種修復區域。SAT／CP 修復子問題後，把成功、局部 UNSAT、衝突或超時回饋給模型，更新當前實例的 latent／adapter；保留多個結構不同的候選。

Ramsey 類構造可把違規 clique／independent-set witnesses 形成衝突圖，讓模型選一批邊共同修改；3-MOLS 可研究保持 Latin 條件的操作，或以完整行列限制約束修復，集中處理兩兩正交性衝突。候選圖及方陣最後仍須按原題完整驗證。

這裡的核心假說是「模型能產生具有可修復全域結構的候選」。違規少不等於存在近的合法解，固定條件下 UNSAT 只否定該修復子問題。模型選擇狹窄構造家族可以用於尋找 witness；若想證明原題不存在解，則另需完備覆蓋。

2026 的 neural LNS 工作將 destroy／repair 與神經約束啟發式結合，在 Sudoku、graph coloring、MaxCut 評估；本專案把 repair 換成或結合精確 SAT／CP 是待驗證設計，不冒充該文已完成的 Ramsey／MOLS 結果。[3]

### 2. 學習關鍵變量與分解，而非僅估計單步分數

結構模型提出變量集合／cubing tree，短預算 solver probes 評估子問題；根據分解成本、總工作量、最難子問題及證書成本更新策略，再遞迴細分難 cubes。

若形式上存在大小 k 的 strong backdoor，且每個 assignment 的殘餘問題都進入某可處理的類別，才可得到 2^k 次殘餘求解的結構界。實用的 solver-dependent backdoor 常只代表有益的變量集合，不能自動套用該理論。

對 UNSAT，每個必要 cube 都需覆蓋與證書；不能跳過模型認為不重要的分支。對 SAT，有一個完整可驗證 witness 即可。所有 probing／cubing 成本都屬 TTO 成本。

Learning Backdoors for MILPs 提供 GAT／對比學習的先例。[4] AlphaMapleSAT 用 deductive feedback 與 MCTS 做 cubing，**不應當作 neural ML 成果**；它是需要比較的非 ML 方法之一。[5]

### 3. 測試期生成結構，再編譯成 solver 可用的規則

模型從問題規格及瓶頸提出計數界限、不變量、可證分解、symmetry-breaking 或 encoding。先以反例搜尋過濾，接著正式證明，完成數學敘述與編碼橋接後交給 adaptive solver。TTO 更新生成類型、證明預算與保留策略。

簡化模型下，若確實省去 17 層完整二元分支，葉節點比為 2^17=131,072。這說明結構性方法的潛在幅度；不表示省去 17 個 SAT 變量就保證 10^5 倍實際加速。

已證蘊涵引理不改變原問題的解集合，主要透過更強傳播、重用或較短推理減少探索。對稱破除則是另一種代表保留／等價變換，須有對應覆蓋證明。

2026 的 verified graph generation 工作把高層圖規格、CNF、對稱破除及 SAT 搜尋接入 Lean；可參考其驗證方向。本次只核實機構摘要與書目，未重現程式，也不視為 ML 加速證據。[6]

### 4. 讓低成本 latent／adapter 成為共用適應層

候選形式是 π_θ(a | state, z)。θ 學到跨實例的策略，z 控制當前實例的 repair 區域、分解偏好、lemma 類型或工具配置。

離線訓練須讓不同 z 產生有用且互補的策略。測試期先固定 θ，用 cross-entropy search、CMA-ES 或 bandit 優化 z；只有觀察到額外淨收益時，再比較小型 adapter／RL 更新。

COMPASS 提供 latent-conditioned policy 與 inference-time 搜尋先例；EAS 提供部分參數適應先例。[1][2][7] 這些是更新機制，不能把更新器便宜或解品質提升解讀為完整精確求解器已加速數個數量級。

## 共用架構與首輪比較

建議保留兩個工作引擎：witness 的 construction＋exact repair，以及完整求解的 cubing＋certificates。它們共用原問題結構編碼、小型策略模型及實例內適應，並接收 Auto-Lemma 路線驗證通過的知識。

所有 GPU 工作均在既有非同步旁路進行，CPU 不等待；fallback 按 ASYNC_FALLBACK 的預算／進度契約控制最壞代價。

每條路線至少比較強傳統方法、同預算隨機／規則選擇、frozen model、latent TTO、adapter TTO。主要依據為取得原題證據的總成本，而不是 surrogate loss、局部成功率或更多並行核心帶來的表面加速。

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

## 初步比較

比較強傳統 solver、同預算非 ML 搜尋、凍結模型、啟用 TTO，以及 TTO＋已驗證引理。對較大尺寸、不同結構與未見問題族分別評估。正式成本與 timeout 規則見 [Evaluation](EVALUATION.md)。

核心假說：**ML 能否在當前實例上學會把計算投入更有價值的位置，使節省的求解成本持續大於適應及驗證的額外成本？**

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
