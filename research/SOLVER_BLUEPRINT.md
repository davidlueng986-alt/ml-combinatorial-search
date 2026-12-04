# Solver blueprint — Test-time learning of verified lemmas

2026-12-04 · 研究與實作藍圖

**研究對象是通用精確求解器。** 使用者交入標準 DIMACS CNF、SMT-LIB 或 CP-SAT 整數模型。系統在求解這個輸入時，從原始約束與正在發生的推理學出新的引理，改善證據產生及完整求解成本。主要交付是一套可執行的 solver、模型權重、可由 Lean 4 重播的證據與獨立盲測結果。最佳可重現端到端目標為 **至少 100,000 倍**，同時衡量總計算工作。[目前可執行的後端和證據邊界](../README.md) · [首輪獨立重跑](../experiments/results/2026-12-04/REPORT.md)

[研究目標](ML_OBJECTIVES.md) · [TTO](TTO.md) · [Auto-Lemma](AUTO_LEMMA.md) · [預測器](LEMMA_PREDICTOR.md) · [Fallback 的條件界](ASYNC_FALLBACK.md) · [盲測定義](EVALUATION.md)

## 1. 對外行為與第一個研究押注

程式接受原生輸入、後端、硬體配置與證據目的地。決策題回傳 SAT 加可重播的原輸入模型，或 UNSAT 加可重播的反證。對有界整數最小化，回傳可行解、目標值及排除更小值的證明。達到預算時可回傳 UNKNOWN 或可行解與目前界限，並保留精確狀態。命令行應讓獨立使用者以同一個輸入跑 baseline、ML 與證據重播。介面建議為 `solve --backend <cadical|z3|cpsat> --mode <baseline|learned> --input FILE --evidence DIR` 和 `verify --input FILE --evidence DIR`，實際命令隨程式提交定版。

**第一個完整後端選 CaDiCaL。** CDCL 已有 clause learning。ML 要從不同衝突的證明中找到共同的約束、去掉多餘前提，或組合數種推理，讓普通傳播能更早得出同一結論。優先探索附小證明的條件子句、等價式、奇偶及整數容量關係。ML 選擇變量、前提、組合與候選證書。證明器提供通用的邏輯及算術語義。Z3 和 CP-SAT 共用這套學習任務，保留各自的型別與傳播機制。Ramsey、MOLS 只作可選壓力樣本。

## 2. 所有後端共享的資料流

| 元件 | 輸入、輸出與用途 |
|---|---|
| 原始模型與對應表 | 保存輸入雜湊、變量型別及域、子句或約束 ID、假設與 objective。記錄 presolve、bit-blast、輔助變量及回到原模型的對應。保留 SMT bit-width、整數性及 CP enforcement literal。 |
| 受保護的 CPU 基線 | 從開始執行完整經典 solver，保留本身的 heuristics、presolve、restarts、worker 組合及最終驗證資源。 |
| 增強 CPU solver | 正常使用經典搜尋。由該 solver 的執行緒在合法時點匯出有限的局部快照及接收已驗證引理。記憶體滿時合併或丟棄舊快照。 |
| GPU / TTO | 讀原輸入與快照，取出反覆付出高成本的局部結構，提出命題、支持前提及證明提示。每題保有自己的搜尋與學習狀態。 |
| 獨立證明 worker | 以原始前提和先前已證命題核對推導，產生證書或局部反例，回傳適用範圍及映射。局部反例幫模型修正該支持集。 |
| 結果與證明帳本 | 匯入的每個結論能追溯至原輸入。第一份已驗證的完整結果勝出。匯出證書、模型版本、時間與資源紀錄，之後取消其他工作。 |

觀測以增強通道為主，讓原基線免受逐次衝突記錄影響。GPU 取得舊快照也可繼續推理。對根公式證出的引理，快照變舊通常改變其效用。當 context、假設或變量對應已改變，則須重新核對適用範圍。CPU 空隊列時立即返回原搜尋。連續有大量引理到達時，依當前效用分批匯入，把匯入、鎖競爭、記憶體與傳播成本記入實測。

## 3. ML 如何學習及在 test time 優化

**表示。** 以有型別的圖表示變量、文字、子句、算術項、限制和局部推理步。用邊標示正負號、係數、前提、推導結果與活躍假設。從可觀測 trace 抽取多次回溯涉及的局部子圖，保留支撐推導的原始 ID。先用小型圖編碼器加結構化 decoder。神經網絡輸出可解析的命題及前提指標，避免每個衝突都呼叫昂貴模型。後端沒有提供的內部事件要由明確的 native instrumentation 取得，或改用現有觀測。

**離線資料。** 強經典 solver 在訓練題上產生證明、衝突及推導。從證明中擷取可重用的子推導、隱去中間步或結論，訓練模型重建倒推所需的前提。加入不同變量重新編號與同源改寫。有效但重複、昂貴、延遲到達的引理是 utility 訓練資料。同一快照、種子與配額下配對執行「加入引理」及「繼續原搜尋」，用完成時間或剩餘工作之差訓練效用。無可複製原生快照時，從同一輸入按一致配置重播至可對齊的邊界，記錄不可對齊或非確定性，並用多次配對估計。證明與求解超時標作截尾觀測。

**當題 TTO。** 初始策略提出若干組（三元組包括候選結論、支持前提、證明步驟）。在本題上反覆改變前提集合、guard、結論和結論組合。證明成功可縮短／推廣下一個假說。局部反例顯示哪些前提不足。推導重複、實際引用與真實完成成本回饋效用模型。先採候選與搜尋分布的 TTO，在廉價的本題經驗足夠時可更新小型 adapter 或排序頭。大模型權重可凍結。比較同提案數的 frozen generator 與相同時間預算的非 ML 搜尋，量出 TTO 和 ML 各自的貢獻。盲題間重設 adapter、候選池、隨機狀態與當題知識。

**三個學習目標。** Success 估計在給定預算內取得可核對證書的機率，Cost 估計候選成功及失敗的時間／工作分布，Utility 估計它在預計到達時對尚餘搜尋的邊際價值。以相同工作單位書寫，一個可實作的優先排序目標為

$$V(L)=\mathbb E[\mathbf1_{\text{已證且及時}}(W_0-W_L)]-\mathbb E[C_{\rm proposal}+C_{\rm proof}+C_{\rm transfer}].$$

其中兩個剩餘工作量從相同匯入時點比較，$W_L$ 已包括導入、額外傳播與持續維護。選擇候選組時，估計相對於已選集合的新增效用。真實反事實效用來自離線配對分支。線上廉價訊號用於更新排序，並用已完成的可比較訓練執行校正。GPU 秒、CPU 秒及 wall time 分別記錄，若要合成單一成本則先聲明計價單位。Rawson 等的 lemma utility 模型是直接前作，其重證後推理步數差的定義，可延伸到動態 solver state。[論文](https://arxiv.org/abs/2303.05854)

## 4. 候選如何成為原輸入的證據

最小候選紀錄包含輸入 ID、後端與編碼對應版本、原始變量、公式型別、guard、候選結論、支持約束 ID、先前已證引理 ID、推導／證書、生成時點。候選、已檢查與已匯入的狀態分別記錄。檢查器僅以原始前提及已有證據的結論為依賴。假設集合 $A$ 下的結論匯出為 $A\Rightarrow L$。臨時 objective cutoff 同樣列入 guard。新變量須有定義與投影證明。Z3 的 pop 或 CP 重建後重新比對 scope。

對小支持集 $S\subseteq F$，可重播 $S\wedge A\wedge\neg L$ 的反證，取得 $F\vdash A\Rightarrow L$。可優先使用短 resolution、unit propagation、GF(2) 加法或整數加權與取整。模型同時尋找便宜證明，因為每次用全題重證一個猜想會消耗原本希望省下的工作。若 $S\wedge A\wedge\neg L$ 有模型，只表示該支持集不足。若要斷定全局猜想為假，仍需原題反例。

**SAT 的具體例子。** 原 CNF 的兩組條款分別完整編碼 $x\oplus a\oplus b=0$ 與 $y\oplus a\oplus b=0$。模型選中這兩組前提及消元方式。核對各組子句後，在 GF(2) 相加消去 $a,b$，得到 $x=y$。匯入 $(\neg x\lor y)$ 與 $(x\lor\neg y)$。在標準分開編碼且 $a,b$ 未定時，只給 $x=0$，原有單位傳播不能直接固定 $y$；新子句立即推出 $y=0$。這個例子展示一次決策如何少掉未來的推理。可分別從小 CNF 支持集為兩條子句導出證書。完整比較須包括會偵測 XOR 或做 Gaussian elimination 的經典方法。

**CP／SMT 的具體例子。** 對布林整數 $x,y,z$，選取三個有證前提 $x+y\le1$、$y+z\le1$、$z+x\le1$。相加再利用整數性推出 $x+y+z\le1$。模型輸出前提、乘子和取整步驟，驗證器重播。新不等式排除鬆弛點 $(1/2,1/2,1/2)$。此例說明同一真命題在不同後端的效用須分別預測。三個成對衝突在 SAT 中已能做相應的布林單位傳播。更一般的 pseudo-Boolean 證據可參考 [VeriPB](https://veripb.org/)。

**高上限版本。** 模型在數十個不同局面中發現相同、經重新編號的短推導，把它提升成帶前提的 proof schema。對每個匹配，在該處核對前提再實例化。若原先 $m$ 處各需工作 $P$，一次發現與證明代價 $A$、每次匹配與套用成本 $v$，這部分的工作由 $mP$ 變為 $A+mv$。更強的 schema 可以導出整組必要關係、使一整類分支提前衝突，或引出原生高效率的約束表示。實際倍率由經典 solver 原本尚未消除的工作及證明到達時間決定。

## 5. 三個後端的落點

| 後端與起始輸入 | 匯入位置與完整證據 | 主要實作工作 |
|---|---|---|
| CaDiCaL，DIMACS CNF | 由增強 solver thread 經 IPASIR-UP callback 匯入已證的外部子句。亦可在連續 solve 間使用增量介面。SAT 時檢查原子句上的 assignment。UNSAT 時將每條外來引理的推導與增強公式的反證組合，回到原始 CNF。 | 固定版本，處理 observed variables、presolve 對應、clause IDs 與 proof logging。導入時 solver 可能把外部子句記成附加 input，須以附帶推導消去這些額外前提。測量觀測變量被 freeze 對 inprocessing 的代價。[IPASIR-UP 論文](https://kfazekas.github.io/papers/FazekasNiemetzPreinerKirchwegerSzeiderBiere-SAT23.pdf) |
| Z3，SMT-LIB；先選量詞自由 Bool／固定寬度 BitVec | 在增強 context 的兩次 check 之間 assert 已證公式。需要搜尋中推導時，於支援的 user-propagator callback 回傳帶理由的 consequence，並處理 push／pop／fresh。 | 用原始 term IDs 和型別重建 Z3 公式。對聲明支援的 Bool／BV fragment 建立 SMT 語義與 bit-blast 的映射，保留 signedness、寬度及溢位語義。擴至整數理論時加入相應算術證明重播。[Z3 Guide](https://microsoft.github.io/z3guide/programming/Example%20Programs/User%20Propagator/) |
| OR-Tools CP-SAT，CpModelProto；先選有界整數、線性及 reified 約束 | 保護原 CPU solve。另一個 worker 對原模型的獨立副本加已證整數 bounds、cardinality 或 nogood，再啟動 solve。記入 copy、presolve、重啟及失去 learned state 的成本。 | 公開回呼用於其支援的 solution／log／bound 事件。細粒度 trail 和同一個搜尋中匯入需固定版本的 C++ 整合。按片段接原生可用的 proof log，或用已證正確的有限編碼取得最終證書。能核對原模型、目標與 bound 才納入已驗證統計。[OR-Tools API](https://or-tools.github.io/docs/pdoc/ortools/sat/python/cp_model.html) |

**Lean 4 終點。** 可滿足時，在原輸入上重播 witness。不可滿足時，證明原輸入導出所有使用過的引理，再使用增強輸入的反證。有界整數最優化以值 $v$ 的可行解及 $F\wedge f(x)<v$ 不可滿足收尾（最大化反轉不等號）。CNF 使用經確認支援的 LRAT 步驟，Bool／BV 可接 Lean 的 bv_check。固定 Lean、mathlib、checker 和版本，記錄使用的公理與原生編譯信任範圍。CP-SAT／SMT 對尚未有 Lean 端到端翻譯的片段可記錄 solver 的結果及驗證狀態。正式 verified 報表只計入完成該鏈的執行。[LRAT](https://arxiv.org/abs/1612.02353) · [mathlib FromLRAT](https://leanprover-community.github.io/mathlib4_docs/Mathlib/Tactic/Sat/FromLRAT.html) · [Lean BVDecide](https://lean-lang.org/doc/api/Lean/Elab/Tactic/BVDecide.html)

## 6. 回退界與盲測主張

令 $T_B$ 為基線獨佔其約定資源至完成驗證的時間，$T_B^{co}$、$T_A^{co}$ 為並行條件下各通道若繼續至完成驗證所需時間，$d$ 為收取勝出結果的額外延遲。若以第一份已驗證結果收尾，則

$$T_{system}\le\min(T_B^{co},T_A^{co})+d.$$

若對指定硬體、資源隔離和執行假設能建立 $T_B^{co}\le(1+\epsilon)T_B+\lambda$，才可給出相對獨佔基線的上界 $(1+\epsilon)T_B+\lambda+d$。給基線預留 CPU、記憶體、頻寬、I/O 與證明驗證能力，測量共置干擾。尚無硬干擾界時，報告可證的競賽界以及實測 slowdown 分布。GPU 推論不在基線的關鍵路徑上。並行輸家直到取消所用資源都算入總工作。

**資料。** SAT 可用 SAT Competition，Z3 採 SMT-LIB 所選 logics，CP-SAT 採有忠實轉譯及原輸入核對的 MiniZinc Challenge 整數模型和原生 CpModelProto。公開語料供訓練與已知資料對照。按來源、生成器、模板及近重複分組，另封存未公開或凍結後產生的新盲實例，以區分已知語料表現。記錄資料 hash、編譯器、庫版本與模型初始化。學習層在當題只取輸入與自身求解回饋。[SAT Competition](https://satcompetition.github.io/) · [SMT-LIB](https://smt-lib.org/benchmarks.shtml) · [MiniZinc Challenge](https://www.minizinc.org/challenge/)

**比較。** 使用原版強後端及符合該 fragment 的競爭性 solver／portfolio，在相同完整答案與驗證要求下比較。記錄同硬體與全系統總資源。另設等成本非 ML 推導／候選搜尋、關閉 TTO、關閉引理、關閉 utility 排序等對照。含 XOR 的資料須對照已有 XOR 推理能力的強傳統方法。benchmark manifest、配對 seeds、時限、選取 baseline 方式及評分在盲測前固定。

**指標。** 各題取已登記 seeds 的成對端到端加速比中位數，報最佳可重現盲題及整體解出數、分位數、退步、超時。比率自載入同一原輸入到第一份完成驗證的答案，包含 ML 啟動、傳輸、驗證及競爭干擾。逐題列明 CPU core-seconds、GPU-seconds、記憶體、證書大小、驗證時間與硬體；可按實際單價或能耗補充總成本，另列訓練支出及攤銷假設。基線在 $H$ 超時而 ML 於 $t$ 完成，該配對只支持 $S>H/t$。例如 $H=86,400$ 秒、$t=1$ 秒，得 $>86,400\times$。不得把未完成者填成精確倍率；兩邊超時報未知。多 seeds 有截尾時按登記方法傳遞可支持的中位數界。

## 7. 一份可交付的研究實作

1. **原生 SAT 執行與證明。** 接好 DIMACS、原版及增強 CaDiCaL、非同步消息、支持集到引理證書、Lean 重播。能以同一 CLI 跑完整 SAT 與 UNSAT 輸入，從輸入到被核對的答案保留完整成本。記錄控制組、resource manifest 與 trace。這條路是之後訓練、驗證與盲測共用的生產路徑。
2. **模型與當題學習。** 用真實 solver traces 建訓練資料；交付 generator、success／cost／utility predictor、權重、訓練命令、TTO 策略與配對效用資料。優先探索能跨多個衝突重用的證明片段及結構關係。公開證明何時到達、改變了甚麼與實際節省的工作。
3. **Z3 與 CP-SAT。** 遷移共用的候選與證書表示；加入受支援的輸入子集、typed proof replay、backend-specific import、原生強對照與性能紀錄。分別報告不更新共享模型時的遷移、額外訓練後的效果，以及支援的 SAT／UNSAT／OPTIMAL 類別。
4. **獨立重跑。** 提交凍結版程式、權重或其固定版本、資料 manifest、硬體配置、原始逐題逐 seed 結果、證據 hash、可下載證據和重跑命令。大檔案放 Drive 或有版本的 artifact store，在 repo 索引。使用獨立程序重新核對證書與整體報表。最佳加速和整體成本同時可由原始數據重算。

固定版本的實作、模型與證據應讓下一位研究者看出三件事：ML 在測試當下發現了甚麼，經典 solver 因而省了哪段推理，以及獨立重跑得到甚麼完整結果。

## AI handoff

在 https://github.com/davidlueng986-alt/ml-combinatorial-search 開發通用 ML 增強求解器。先讀 AGENTS.md 和 research/SOLVER_BLUEPRINT.md，檢查最新程式與實驗，直接實作。以 CaDiCaL 接通完整 SAT、UNSAT 與 Lean 4 證據鏈，再遷移 Z3、CP-SAT。讓 CPU 基線持續運行，GPU 在 test time 從求解軌跡提出可證引理，訓練 success／cost／utility predictor，用已驗證引理降低剩餘搜尋成本。用強經典基線做獨立盲測，目標最佳可重現端到端加速 ≥10^5。提交程式、權重、證書、逐題數據與重跑命令，標明已實現的結果及下一個實際瓶頸。Ramsey／MOLS 僅作 benchmark。
