# Verified Seed References

查閱日期：2026-11-29（Asia/Taipei）。

以下為起始來源，支援研究定位與組件設計；不是完整文獻綜述、新穎性判定或本專案重現結果。論文摘要中的成果屬原作者報告。除 Rawson et al. 的相關方法段落及 Lean 文件外，本次主要核實論文摘要和書目資料。

## 1. Active Search

**Irwan Bello, Hieu Pham, Quoc V. Le, Mohammad Norouzi, Samy Bengio. Neural Combinatorial Optimization with Reinforcement Learning.** 2016，修訂版 2017。

- Primary source: https://arxiv.org/abs/1611.09940
- 關聯：比較在訓練圖集上學習與針對單一測試圖學習；為逐實例模型優化提供起點。
- 範圍：主要為 TSP 等組合優化實驗，不能直接外推為本專案所需的完整 UNSAT 證明加速。

## 2. Efficient Active Search

**André Hottung, Yeong-Dae Kwon, Kevin Tierney. Efficient Active Search for Combinatorial Optimization Problems.** ICLR 2022；preprint 2021。

- Primary source: https://arxiv.org/abs/2106.05126
- 關聯：只更新部分參數的測試期 active search，以降低調整整個模型的時間與記憶體成本。
- 範圍：提供 TTO 方法參考；精確 SAT／CP／MILP 與形式證書的整合仍需另行驗證。

## 3. Lemma Generation and Utility

**Michael Rawson, Christoph Wernhard, Zsolt Zombori, Wolfgang Bibel. Lemmas: Generation, Selection, Application.** TABLEAUX 2023。

- Primary source: https://arxiv.org/abs/2303.05854
- Full text: https://arxiv.org/html/2303.05854v2
- DOI: https://doi.org/10.1007/978-3-031-43513-3_9
- 關聯：研究生成、選擇及使用引理；utility model 使用 conjecture、lemma、axioms 等資訊，並以 prover 行為衡量效用。
- 範圍：condensed detachment ATP；不是 Lean 4，也不能據此宣稱通用 SAT／MILP 數量級加速。

## 4. LeanConjecturer

**Naoto Onda, Kazumi Kasaura, Yuta Oriike, Masaya Taniguchi, Akiyoshi Sannai, Sho Sonoda. LeanConjecturer: Automatic Generation of Mathematical Conjectures for Theorem Proving.** 2025。

- Primary source: https://arxiv.org/abs/2506.22005
- 關聯：結合規則式 context extraction 與 LLM，產生 Lean 4 命題，並研究其作為訓練資料的用途。
- 範圍：提供形式命題生成參考；未據此建立本專案的當前實例 runtime utility loop。

## 5. Conjecturing-Proving Loop

**Kazumi Kasaura, Naoto Onda, Yuta Oriike, Masaya Taniguchi, Akiyoshi Sannai, Sho Sonoda. Discovering New Theorems via LLMs with In-Context Proof Learning in Lean.** 初版 2025；查閱 v4，2026-06-29。

- Primary source: https://arxiv.org/abs/2509.14274
- 關聯：迭代生成命題並嘗試 Lean 4 證明，將已有定理與形式證明放回 context，不修改模型參數。
- 範圍：可作測試期記憶與證明回饋參考；對精確組合 solver 的效用需獨立實驗。

## 6. Lean 4 Verification

**Lean 官方文件。**

- SAT／LRAT integration: https://lean-lang.org/doc/api/Lean/Elab/Tactic/BVDecide.html
- Proof validation: https://lean-lang.org/doc/reference/latest/ValidatingProofs/
- 關聯：Bool／BitVec 的 SAT 求解、LRAT 檢查與重放，以及公理依賴與定理敘述驗證。
- 範圍：不是任意 CP／MILP 證據的現成通用入口。API 文件記載 compiled reflection 的 compiler 信任依賴；實作時須按固定版本核實，不將 native reflection 描述為純 kernel replay。

## 7. CUDA 非同步語義

**NVIDIA 官方文件，查閱 2026-11-29。**

- API synchronization: https://docs.nvidia.com/cuda/cuda-runtime-api/api-sync-behavior.html
- Asynchronous execution: https://docs.nvidia.com/cuda/cuda-programming-guide/02-basics/asynchronous-execution.html
- 關聯：API 名稱中的 Async 不構成任意參數與資源狀態下均不阻塞的保證；streams／events 的並行能力取決於條件。
- 設計推論：GPU runtime 呼叫放在旁路 workers，CPU solver 只取已就緒訊息；額外硬件與資源競爭仍須量測。

## 8. NeuroCore 與求解器引導

**Daniel Selsam, Nikolaj Bjørner. Guiding High-Performance SAT Solvers with Unsat-Core Predictions.** SAT 2019。

- Primary source: https://arxiv.org/abs/1903.04671
- 關聯：神經預測週期性調整傳統 SAT solver 的變量 activity scores，提供 ML 與既有 solver 結合的先例。
- 範圍：本次核實摘要及書目資料；不把其結果當作本專案 10^5 加速、無條件不退步或非同步設計的證據，也不將歷史 baseline 當作目前 SOTA。

## 下一輪文獻問題

1. 哪些 test-time 方法已在 exact SAT／CP／MILP 上計入完整推論與驗證成本？
2. 哪些工作預測的是 lemma provability，哪些預測下游 runtime utility？
3. 是否已有當前實例的生成—證明—注入—回饋迴圈，並評估負效用和多引理交互作用？
4. 哪些 proof certificate／encoding bridges 能支援目標問題規模並接入 Lean 4？
5. 各目標數學問題的最新精確狀態、最佳編碼及可重現 baseline 是甚麼？

## 本次補充：TTO 機制與可訓練預測器

查閱日期同為 2026-11-29。下列是方法先例，不是本專案重現結果或 10^5 倍加速證據。

| 來源 | 與本專案的關係 | 本次核實範圍 |
|---|---|---|
| Rögnvaldsson et al., [Optimizing the Cost-Quality Tradeoff of Agentic Theorem Provers in Lean](https://arxiv.org/html/2606.04883v3), 2026 | 失敗軌跡的 logistic success predictor 與成本 routing；[官方訓練流程](https://github.com/eth-sri/optimizing-lean-agents) | 論文方法段及 repo README；未執行訓練 |
| Lample et al., [HyperTree Proof Search](https://arxiv.org/html/2205.11491v1), 2022 | 從 proof-search 狀態訓練 critic | 方法段；不是 budget-calibrated lemma utility |
| Wang et al., [DT-Solver](https://aclanthology.org/2023.acl-long.706/), 2023 | Proof-level value 與動態搜尋預算 | 出版摘要與書目 |
| Chalumeau et al., [COMPASS](https://papers.nips.cc/paper_files/paper/2023/hash/18d3a2f3068d6c669dcae19ceca1bc24-Abstract-Conference.html), 2023 | Latent-conditioned policy 的測試期適應 | 論文摘要及方法檢索 |
| Xu et al., [Neural LNS](https://arxiv.org/abs/2603.20801), 2026 | Destroy／repair 與神經約束啟發式；本專案 exact repair 是延伸提案 | 摘要與書目 |
| Cai et al., [Learning Backdoors for MILPs](https://arxiv.org/abs/2401.10467), 2024 | MCTS 資料、GAT／對比學習；solver-dependent backdoors | 摘要與書目 |
| Jha et al., [AlphaMapleSAT v2](https://arxiv.org/html/2401.13770v2), 2026 | Deductive MCTS cubing 的非 ML 對照 | 方法與實驗段；不可把並行 wall-time 等同總工作下降 |
| Kirchweger et al., [Verified Graph Generation with SAT Modulo Symmetries and Lean](https://repositum.tuwien.at/handle/20.500.12708/231739), IJCAR 2026 | 高層圖規格、CNF、symmetry breaking、solver 的驗證連接 | 機構摘要與書目，未審核完整實作 |

原始問題狀態、最新 SOTA baseline 及以上組件的具體可重現版本，仍須在實作及正式盲測前核實。
