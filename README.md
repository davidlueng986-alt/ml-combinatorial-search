# ML Combinatorial Search

**Machine learning for orders-of-magnitude reductions in exact combinatorial solving.**

建立日期：2026-11-29（Asia/Taipei）  
狀態：研究初始化；以下是目標、初步假說與候選路線，尚未有本專案實驗結果。

## 核心目標

以 **Machine Learning 為核心**，學習問題結構、搜尋策略與可驗證的數學知識，在不依賴頂級超算的前提下，將 SAT／CP／MILP 等精確求解工具解決困難組合問題所需的**總計算成本壓低數個數量級**。

研究追求的是可重現的搜尋與證明效率突破，以及跨問題、跨工具的遷移能力。以 100×、1,000×、10,000× 端到端加速作為有待驗證的研究目標；3-MOLS(10)、Ramsey R(3,10)／R(5,5) 是具挑戰性的目標問題。實驗開始前須另外核實各題最新狀態、精確原題及已有最佳方法。

長期願景是在有結構的問題族上取得逼近多項式的實際 scaling；數量級加速本身不構成最壞情況複雜度變為多項式的證明。

## 兩個初步想法

| 路線 | 核心問題 | 文件 |
|---|---|---|
| **A. Test-Time Optimization（TTO）** | 能否在求解當前實例時，優化模型、候選解、搜尋控制、求解器配置及表示，直接省下數個數量級的工作？ | [TTO：15 類候選方法](research/TTO.md) |
| **B. Test-Time Auto-Lemma Generation** | 能否動態產生真正有用的引理，結合 Lemma Success／Utility Prediction、Lean 4 最終驗證與 SAT／CP／MILP／其他工具，壓縮後續搜尋？ | [Auto-Lemma 研究路線](research/AUTO_LEMMA.md) |

兩條路線目前並列、可以組合。Auto-Lemma Generation 應發生在 **test time**；生成器及預測器可以預訓練，也可以利用當前實例的已驗證回饋繼續適應。模型形式不限於 LLM，可研究 GNN、專用 policy／value model、可微模型或混合架構。

## 成果判準

- **效率：** 計入適應、推論、生成、證明、轉換、求解及最終驗證成本；訓練與資料成本另行完整披露並報告攤銷假設。
- **數學正確性：** 最終結果以 Lean 4 驗證，對應原始數學敘述及其求解器編碼；可行構造與不存在性證明分開處理。
- **ML 的貢獻：** 對照強傳統方法、同預算非 ML 搜尋，以及關閉適應／生成／預測器的消融。
- **泛化：** 從可重現的困難實例梯度進入前沿問題；跨尺寸、結構、問題族和求解器的能力分別測量。

完整指標與成本口徑見 [Evaluation](research/EVALUATION.md)。目前沒有可宣稱的加速倍數、已解前沿問題或已完成 solver／Lean 實作。

## 工作區

- **公開 GitHub：** https://github.com/davidlueng986-alt/ml-combinatorial-search
- **Google Drive：** https://drive.google.com/drive/folders/1muLFYAgIWiMGzsaPSSczK4UnAIGH-cSF
- [研究工作原則](AGENTS.md)
- [實驗入口與紀錄格式](experiments/README.md)
- [已核實的起始文獻](references/README.md)

GitHub 保存版本化研究文件及後續程式；Drive 保存研究文件副本，並可承接較大的資料、模型與實驗產物。此次初始化同步相同文件；後續更新須記錄 commit／版本，未設定持續自動同步。

## 第一個可檢驗的研究問題

**在相同資源預算下，當前實例的 ML 適應或已驗證新引理，能否使原問題取得完整證據所需的總成本，低於最佳合理 baseline？**

先建立可重現的 baseline 與完整驗證路徑，再逐步擴大成本差距及外推範圍。兩條初步路線均保持開放，由實驗證據決定下一步。
