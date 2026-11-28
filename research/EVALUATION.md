# Evaluation Protocol

狀態：初始化協議；尚無實驗資料。

## 主要成功指標

在相同原題、結果要求與資源條件下，比較取得完整可驗證結果的成本。

S_online = T_baseline / T_ML_total

T_ML_total 須包括預處理、適應、推論、候選生成、失敗嘗試、引理證明／驗證、編碼轉換、solver 求解、證書輸出及最終驗證。Baseline 也須計入相同標準的證據產生與驗證。

若流程並行，端到端時間用實際 elapsed wall time；不可把重疊階段相加冒充 wall time。另報 CPU core-hours、GPU-hours、峰值 RAM／VRAM，以及可取得的能源／費用。

離線訓練與資料生成另報完整成本；同時報告首次使用總成本及明確重用次數下的攤銷成本。已有 pretrained model 的外部成本與本專案新增成本分開標記。

## 對照與資料

- 使用有競爭力、配置合理的傳統精確 solver 及適當編碼；比較非 ML 的隨機化、portfolio、local search 或預處理。
- 在相同硬件與總預算下比較；更多 GPU 帶來的並行收益不能當作搜尋工作壓縮。
- 分開比較 frozen model、TTO、lemma generation、success prediction、utility prediction 與完整系統。
- 固定實例、seed、版本、預算及停止規則；對可負擔的實例重複執行並報分布。
- 訓練／驗證／測試依結構或生成家族分割，檢查同構重複及隱性答案洩漏。
- 可使用當前測試實例的合法 solver／verifier feedback；跨實例累積學習另行定義並披露。

## 完成證據與報告

| 結果 | 必需證據 |
|---|---|
| 找到構造／SAT | 原題條件下的完整 witness 檢查及 Lean 對應 |
| UNSAT／不存在 | 完整證書或形式證明，包含編碼與覆蓋關係 |
| 精確最優值 | 可行解與相符的有效界限，連接原始目標 |
| 部分改進／超時 | 明確標示未完成，不等同於原題結案 |

主指標：端到端 time-to-certificate、固定預算 solved-rate、總資源成本。

輔助指標：nodes、conflicts、propagation、證明大小、驗證時間、lemma 命中與負效用比例。節點下降 99.99% 不自動代表時間加速 10,000×。

Timeout 是未觀察到的完成時間。若 baseline 超時而新方法完成，只報可支持的加速下界、時間限制及 solved-rate，不填造 baseline 完成時間。統計須包含失敗案例，不能只平均兩組都容易解出的題目。

## 研究目標與外推

100×／1,000×／10,000× 是待驗證的目標。每個倍數必須附具體問題族、實例範圍、baseline、硬件、完整成本及證據。

由可重現實例建立尺寸梯度，再研究 3-MOLS(10)、Ramsey R(3,10)／R(5,5) 等目標；開始前核實最新狀態。跨尺寸、跨問題族、跨工具的泛化分別證明。有限尺寸的 scaling 擬合不構成漸近多項式時間的數學證明。
