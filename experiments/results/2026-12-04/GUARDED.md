# 遮蔽奇偶式的獨立重跑

對照為原版 CaDiCaL、Kissat 4.0.4，以及 CaDiCaL 加相同 resolution 恢復機制和無模型 GF(2) 消元。逐 seed 取最快已核驗的經典對照。模型在第二輪最佳的可重現端到端比率是 **0.809×**。同一題以兩環境較低的中位數衡量。兩輪合計最佳仍是首輪的 **0.979×**。[首輪](REPORT.md)

| 實例 | 答案 | 本地 ML／最快經典 | Actions ML／最快經典 |
|---|---|---:|---:|
| guarded-76 | UNSAT | 0.602× | 0.426× |
| guarded-104 | UNSAT | 0.460× | 0.447× |
| guarded-128 | SAT | 1.014× | 0.809× |
| guarded-166 | UNSAT | 0.547× | 0.433× |
| guarded-182 | SAT | 0.688× | 0.798× |

三道 UNSAT 題的 ML 通道分別恢復 76、104、166 個被條件子句遮蔽的奇偶式。原版 CaDiCaL 與 Kissat 在兩環境的 3 個 seed 均達 8 秒預算。只對原版 CaDiCaL，比率的可重現中位下界約為 12.33×、13.08×、12.05×。使用同一恢復規則的經典消元較早完成。方法的收益來自找回整個仿射系統後消元，現有模型排序的時間優勢未能跨環境重現。

## 成本

每列加總同一模式的 5 題 × 3 seed。兩環境的 90 個狀態完全一致，每環境各有 72 份完整證書。比較所用的冷啟動時間包含計時中的 proof 生成、翻譯、Lean 重播和輸家取消。

| 模式 | 每環境核驗數 | 本地 wall s | 本地 CPU core-s | Actions wall s | Actions CPU core-s |
|---|---:|---:|---:|---:|---:|
| 原版 CaDiCaL | 6/15 | 73.50 | 75.43 | 73.15 | 74.06 |
| Kissat | 6/15 | 73.92 | 71.13 | 73.13 | 73.09 |
| 經典恢復及 GF(2) | 15/15 | 3.97 | 4.86 | 3.24 | 4.86 |
| 規則排序 | 15/15 | 6.59 | 13.39 | 6.34 | 15.96 |
| 凍結模型 | 15/15 | 6.70 | 13.83 | 6.21 | 15.61 |
| 模型加當題適應 | 15/15 | 6.21 | 13.00 | 6.47 | 16.37 |

第二輪量測合計本地 191.64 CPU core-s、Actions 199.95 CPU core-s。兩輪 450 次計時執行合計 **541.72 CPU core-s**。兩組資料收集與模型擬合合計 **76.13 CPU core-s**。這些成本涵蓋最終的訓練與 benchmark 執行。開發試跑及計時之後的證書覆核另計。CUDA 有實作和重跑程式，Kaggle 當時兩個 GPU batch 名額已滿，兩輪實測均為 CPU。

第二組權重從 48 道開發題的 528 個提案訓練。362 個通過 Lean、324 個有配對效用。新測試實例在方案與權重凍結後生成，與訓練共享生成機制，seed 和尺寸獨立。[擴充權重](../../../models/guarded-parity.json) · [訓練數據與統計](guarded-training/)

## 證據和重跑

- [本地 90 筆逐題數據](guarded-local/per-instance.json) · [環境](guarded-local/environment.json) · [統計](guarded-local/summary.json)
- [Actions 90 筆逐題數據](guarded-actions/per-instance.json) · [環境](guarded-actions/environment.json) · [統計](guarded-actions/summary.json)
- [通過的 Actions 執行](https://github.com/davidlueng986-alt/ml-combinatorial-search/actions/runs/47275838598) · [72 份完整證據與軌跡封存](https://github.com/davidlueng986-alt/ml-combinatorial-search/actions/runs/47275838598/artifacts/15813406927)。ZIP SHA-256 為 `050d4f2f57bdd10de7e4eae0e248ff9c7827fa53973bec2fd048c8100fd89690`。
- [永久的 guarded-76 反證](guarded-resolution-evidence/certificate.json)。證書直接引用原 CNF 的條件子句，先做 resolution，再做奇偶消元。
- [Z3／CP-SAT 核驗樣本與命令](typed-evidence/README.md) · [非空外部引理及 LRAT](nonempty-injection/certificate.json)

程式與權重凍結於 [73a3151](https://github.com/davidlueng986-alt/ml-combinatorial-search/commit/73a315123add23405b80a9bb69894fa38563b7c7)。[輸入 manifest](../../guarded/manifest.json) 隨 [60ee5cb](https://github.com/davidlueng986-alt/ml-combinatorial-search/commit/60ee5cbf1446a986ff87e2e291550c494864adf0) 提交。本地重跑加上計時後清理大型中間 proof，求解、模型、時間預算及核對器沿用凍結版本。

```bash
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1
bash scripts/build.sh
bash scripts/build-kissat-control.sh
python -m experiments.benchmark --inputs experiments/guarded --out runs/guarded \
  --weights models/guarded-parity.json --recover-parity --compact --timeout 8 \
  --modes baseline gauss kissat rule learned frozen
python -m experiments.export_evidence --run runs/guarded --out runs/guarded-evidence
case_dir=experiments/results/2026-12-04/guarded-resolution-evidence
python -m mlcs verify --input "$case_dir/original.cnf" --evidence "$case_dir"
```
