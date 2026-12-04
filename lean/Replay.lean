import Lean.Data.Json
import Std.Tactic.BVDecide.LRAT.Checker
import Std.Tactic.BVDecide.LRAT.Parser

open Lean Std.Sat
open Std.Tactic.BVDecide

namespace Replay

abbrev Clause := CNF.Clause Nat
abbrev Assignment := Nat → Bool

def parity : List Bool → Bool
  | [] => false
  | b :: bs => b ^^ parity bs

def patterns : Nat → List (List Bool)
  | 0 => [[]]
  | n+1 => (patterns n).map (false :: ·) ++ (patterns n).map (true :: ·)

theorem mem_patterns (bs : List Bool) : bs ∈ patterns bs.length := by
  induction bs with
  | nil => simp [patterns]
  | cons b bs ih => cases b <;> simp [patterns, ih]

def block (vs : List Nat) (bs : List Bool) : Clause :=
  List.zipWith (fun v b => (v, !b)) vs bs

theorem eval_block_self (a : Assignment) (vs : List Nat) :
    (block vs (vs.map a)).eval a = false := by
  induction vs with
  | nil => rfl
  | cons v vs ih =>
    change ((a v == !a v) || (block vs (vs.map a)).eval a) = false
    rw [ih]
    cases a v <;> rfl

theorem eq_of_eval_block_false (a : Assignment) (vs : List Nat) (bs : List Bool)
    (hn : bs.length = vs.length) (h : (block vs bs).eval a = false) : bs = vs.map a := by
  induction vs generalizing bs with
  | nil => have : bs = [] := List.length_eq_zero_iff.mp hn; simp [this]
  | cons v vs ih =>
    cases bs with
    | nil => simp at hn
    | cons b bs =>
      simp only [block, List.zipWith_cons_cons, CNF.Clause.eval_cons, Bool.or_eq_false_iff] at h
      have hb : b = a v := by cases h₁ : a v <;> cases b <;> simp_all
      simp only [List.map_cons, List.cons.injEq]
      exact ⟨hb, ih bs (Nat.succ.inj hn) h.2⟩

theorem patterns_length {n : Nat} {bs : List Bool} (h : bs ∈ patterns n) :
    bs.length = n := by
  induction n generalizing bs with
  | zero => simpa [patterns] using h
  | succ n ih =>
    simp only [patterns, List.mem_append, List.mem_map] at h
    rcases h with ⟨xs, hx, rfl⟩ | ⟨xs, hx, rfl⟩ <;> simp [ih hx]

def toggle (vs : List Nat) (v : Nat) :=
  if vs.contains v then vs.erase v else v :: vs

theorem parity_erase (a : Assignment) (vs : List Nat) (v : Nat) (hm : v ∈ vs) :
    parity ((vs.erase v).map a) = (a v ^^ parity (vs.map a)) := by
  induction vs with
  | nil => simp at hm
  | cons x xs ih =>
    by_cases he : x = v
    · subst x
      simp [parity]
    · have htail : v ∈ xs := (List.mem_cons.mp hm).resolve_left (Ne.symm he)
      have hbe : (x == v) = false := by simp [he]
      simp only [List.erase_cons, hbe, Bool.false_eq_true, if_false, List.map_cons, parity]
      rw [ih htail]
      cases a x <;> cases a v <;> cases parity (List.map a xs) <;> rfl

theorem parity_toggle (a : Assignment) (vs : List Nat) (v : Nat) :
    parity ((toggle vs v).map a) = (a v ^^ parity (vs.map a)) := by
  unfold toggle
  split
  · apply parity_erase
    simpa using ‹vs.contains v = true›
  · rfl

theorem parity_fold (a : Assignment) (xs ys : List Nat) :
    parity ((xs.foldl toggle ys).map a) = (parity (xs.map a) ^^ parity (ys.map a)) := by
  induction xs generalizing ys with
  | nil => simp [parity]
  | cons x xs ih =>
    simp only [List.foldl_cons, ih, parity_toggle, List.map_cons, parity]
    cases a x <;> cases parity (List.map a xs) <;> cases parity (List.map a ys) <;> rfl

structure Row where
  vars : List Nat
  rhs : Bool

def Row.holds (r : Row) (a : Assignment) :=
  parity (r.vars.map a) = r.rhs

def Row.add (r s : Row) : Row :=
  ⟨r.vars.foldl toggle s.vars, r.rhs ^^ s.rhs⟩

theorem row_add_sound (a : Assignment) (r s : Row) (hr : r.holds a) (hs : s.holds a) :
    (r.add s).holds a := by
  unfold Row.holds at *
  simp [Row.add, parity_fold, hr, hs]

def Row.clauses (r : Row) : CNF Nat :=
  ((patterns r.vars.length).filter (fun bs => parity bs != r.rhs)).map (block r.vars)

theorem row_clause_sound (a : Assignment) (r : Row) (c : Clause)
    (hr : r.holds a) (hc : c ∈ r.clauses) : c.eval a = true := by
  simp only [Row.clauses, List.mem_map, List.mem_filter] at hc
  obtain ⟨bs, ⟨hm, hp⟩, rfl⟩ := hc
  cases h : (block r.vars bs).eval a with
  | true => rfl
  | false =>
    have he := eq_of_eval_block_false a r.vars bs (patterns_length hm) h
    rw [he, show parity (r.vars.map a) = r.rhs from hr] at hp
    simp at hp

structure Resolution where
  pivot : Nat
  positive : Nat
  negative : Nat

def resolutionCovers (f : Array Clause) (c : Clause) (res : Resolution) : Bool :=
  (f[res.positive]?).any fun pos => (f[res.negative]?).any fun neg =>
    pos.all (fun lit => lit == (res.pivot, true) || c.contains lit) &&
    neg.all (fun lit => lit == (res.pivot, false) || c.contains lit)

def rowInput (f : Array Clause) (r : Row) (indices : List Nat) (resolutions : List Resolution) : Bool :=
  r.clauses.all fun c =>
    (indices.any fun i => (f[i]?).any fun d => d.all fun lit => c.contains lit) ||
    resolutions.any (resolutionCovers f c)

theorem eval_of_mem {a : Assignment} {f : CNF Nat} (h : f.eval a = true) {c : Clause}
    (hc : c ∈ f) : c.eval a = true :=
  List.all_eq_true.mp h c hc

theorem eval_of_subset (a : Assignment) {c d : Clause}
    (hs : ∀ lit ∈ d, lit ∈ c) (hd : d.eval a = true) : c.eval a = true := by
  obtain ⟨l, hl, he⟩ := List.any_eq_true.mp hd
  exact List.any_eq_true.mpr ⟨l, hs l hl, he⟩

theorem eval_of_cover (a : Assignment) {c d : Clause} (v : Nat) (b : Bool)
    (hs : d.all (fun lit => lit == (v, b) || c.contains lit) = true)
    (hd : d.eval a = true) (hb : a v = !b) : c.eval a = true := by
  obtain ⟨lit, hm, he⟩ := List.any_eq_true.mp hd
  have hc := List.all_eq_true.mp hs lit hm
  simp only [Bool.or_eq_true, beq_iff_eq, List.contains_iff_mem] at hc
  rcases hc with rfl | hc
  · change (a v == b) = true at he
    cases b <;> simp [hb] at he
  · exact List.any_eq_true.mpr ⟨lit, hc, he⟩

theorem resolution_covers_sound (f : Array Clause) (c : Clause) (res : Resolution)
    (a : Assignment) (hf : CNF.eval a f.toList = true)
    (h : resolutionCovers f c res = true) : c.eval a = true := by
  cases ep : f[res.positive]? with
  | none => simp [resolutionCovers, ep] at h
  | some pos =>
    cases en : f[res.negative]? with
    | none => simp [resolutionCovers, ep, en] at h
    | some neg =>
      simp only [resolutionCovers, ep, en, Option.any_some, Bool.and_eq_true] at h
      have mp : pos ∈ f.toList := List.mem_of_getElem? (by simpa using ep)
      have mn : neg ∈ f.toList := List.mem_of_getElem? (by simpa using en)
      cases ha : a res.pivot with
      | false => exact eval_of_cover a res.pivot true h.1 (eval_of_mem hf mp) ha
      | true => exact eval_of_cover a res.pivot false h.2 (eval_of_mem hf mn) ha

theorem row_input_sound (f : Array Clause) (r : Row) (ids : List Nat)
    (resolutions : List Resolution) (a : Assignment)
    (h : rowInput f r ids resolutions = true) (hf : CNF.eval a f.toList = true) :
    r.holds a := by
  unfold Row.holds
  by_cases hn : parity (r.vars.map a) = r.rhs
  · exact hn
  exfalso
  let bs := r.vars.map a
  let c := block r.vars bs
  have hmem : c ∈ r.clauses := by
    refine List.mem_map.mpr ⟨bs, List.mem_filter.mpr ⟨?_, ?_⟩, rfl⟩
    · simpa [bs] using mem_patterns bs
    · simpa [bs] using hn
  have accepted := List.all_eq_true.mp h c hmem
  simp only [Bool.or_eq_true] at accepted
  have ht : c.eval a = true := by
    rcases accepted with direct | derived
    · obtain ⟨i, _, hi⟩ := List.any_eq_true.mp direct
      cases e : f[i]? with
      | none => simp [e] at hi
      | some d =>
        simp [e] at hi
        have hd : d ∈ f.toList := List.mem_of_getElem? (by simpa using e)
        exact eval_of_subset a (by simpa using hi) (eval_of_mem hf hd)
    · obtain ⟨res, _, hr⟩ := List.any_eq_true.mp derived
      exact resolution_covers_sound f c res a hf hr
  simp [c, bs, eval_block_self] at ht

inductive Step where
  | given (row : Row) (indices : List Nat) (resolutions : List Resolution)
  | add (left right : Nat)

def rowStep (f : Array Clause) (known : Array Row) : Step → Option Row
  | .given r ids resolutions => if rowInput f r ids resolutions then some r else none
  | .add i j => do
    let r ← known[i]?
    let s ← known[j]?
    pure (r.add s)

def RowsHold (rs : Array Row) (a : Assignment) : Prop :=
  ∀ (i : Nat) (r : Row), rs[i]? = some r → r.holds a

theorem row_step_sound (f : Array Clause) (rs : Array Row) (st : Step) (r : Row)
    (a : Assignment) (hf : CNF.eval a f.toList = true) (hs : RowsHold rs a)
    (h : rowStep f rs st = some r) : r.holds a := by
  cases st with
  | given s ids resolutions =>
    simp only [rowStep] at h
    split at h
    · cases h
      exact row_input_sound f r ids resolutions a (by assumption) hf
    · contradiction
  | add i j =>
    cases ei : rs[i]? <;> cases ej : rs[j]? <;> simp [rowStep, ei, ej] at h
    rename_i s t
    subst r
    exact row_add_sound a s t (hs i _ ei) (hs j _ ej)

def rowSteps (f : Array Clause) (rs : Array Row) : List Step → Option (Array Row)
  | [] => some rs
  | st :: rest => do
    let r ← rowStep f rs st
    rowSteps f (rs.push r) rest

theorem row_steps_sound (f : Array Clause) (rs out : Array Row) (steps : List Step)
    (a : Assignment) (hf : CNF.eval a f.toList = true) (hs : RowsHold rs a)
    (h : rowSteps f rs steps = some out) : RowsHold out a := by
  induction steps generalizing rs with
  | nil =>
    have he : rs = out := by simpa [rowSteps] using h
    simpa [← he] using hs
  | cons st rest ih =>
    cases e : rowStep f rs st with
    | none => simp [rowSteps, e] at h
    | some r =>
      simp [rowSteps, e] at h
      apply ih (rs.push r) _ h
      intro i q hq
      rw [Array.getElem?_push] at hq
      split at hq
      · cases hq
        exact row_step_sound f rs st r a hf hs e
      · exact hs i q hq

def checkedClauses (f : Array Clause) (steps : List Step)
    (entries : List (Nat × Clause)) : Option (CNF Nat) := do
  let rs ← rowSteps f #[] steps
  if entries.all (fun (i, c) => (rs[i]?).any fun r => r.clauses.contains c) then
    some (entries.map Prod.snd)
  else none

theorem imported_sound (f : Array Clause) (steps : List Step) (entries : List (Nat × Clause))
    (out : CNF Nat) (a : Assignment) (hf : CNF.eval a f.toList = true)
    (h : checkedClauses f steps entries = some out) : CNF.eval a out = true := by
  unfold checkedClauses at h
  cases e : rowSteps f #[] steps with
  | none => simp [e] at h
  | some rs =>
    simp [e] at h
    obtain ⟨hall, rfl⟩ := h
    apply List.all_eq_true.mpr
    intro c hc
    obtain ⟨⟨i,d⟩, hm, rfl⟩ := List.mem_map.mp hc
    have hi := hall i d hm
    cases er : rs[i]? with
    | none => simp [er] at hi
    | some r =>
      exact row_clause_sound a r d
        (row_steps_sound f #[] rs steps a hf (by simp [RowsHold]) e i r er)
        (by simpa [er] using hi)

theorem unsat_sound (f : Array Clause) (steps : List Step) (entries : List (Nat × Clause))
    (out : CNF Nat) (cert : Array LRAT.IntAction)
    (h : checkedClauses f steps entries = some out)
    (hp : LRAT.check cert (f.toList ++ out) = true) : CNF.Unsat f.toList := by
  intro a
  cases he : CNF.eval a f.toList with
  | false => rfl
  | true =>
    have hi := imported_sound f steps entries out a he h
    have hu := LRAT.check_sound cert (f.toList ++ out) hp a
    simp [he, hi] at hu

theorem sat_sound (f : Array Clause) (as : Array Bool)
    (h : CNF.eval (fun i => as[i]?.getD false) f.toList = true) :
    ∃ a, CNF.Sat a f.toList := ⟨_, h⟩

theorem empty_row_sound (f : Array Clause) (steps : List Step) (i : Nat)
    (h : checkedClauses f steps [(i, [])] = some [[]]) : CNF.Unsat f.toList := by
  intro a
  cases e : CNF.eval a f.toList with
  | false => rfl
  | true => simpa using imported_sound f steps [(i, [])] [[]] a e h

#print axioms imported_sound
#print axioms unsat_sound
#print axioms sat_sound
#print axioms empty_row_sound

def tokens (s : String) : List String :=
  (s.split Char.isWhitespace).filter (· != "")

def literal (x : Int) : Std.Sat.Literal Nat := (x.natAbs - 1, x > 0)

def required (o : Option α) (msg : String) : Except String α :=
  match o with
  | some x => .ok x
  | none => .error msg

def parseCNF (s : String) : Except String (Nat × Array Clause) := do
  let lines := (s.splitOn "\n").map tokens |>.filter fun line =>
    match line with
    | [] => false
    | "c" :: _ => false
    | _ => true
  match lines with
  | ["p", "cnf", nv, nc] :: body =>
    let n ← required nv.toNat? "invalid variable count"
    let m ← required nc.toNat? "invalid clause count"
    let mut cs := #[]
    let mut clause := []
    for word in body.flatten do
      let x ← required word.toInt? "invalid literal"
      if x == 0 then
        cs := cs.push clause.reverse
        clause := []
      else if x.natAbs > n then throw "literal outside DIMACS header"
      else clause := literal x :: clause
    if !clause.isEmpty || m != cs.size then throw "DIMACS clause count mismatch"
    return (n, cs)
  | _ => throw "invalid DIMACS header"

def readStep (j : Json) : Except String Step := do
  let kind : String ← j.getObjValAs? String "kind"
  if kind == "add" then
    return .add (← j.getObjValAs? Nat "left") (← j.getObjValAs? Nat "right")
  else if kind == "given" then
    let vars ← j.getObjValAs? (List Nat) "vars"
    if vars.length > 6 then throw "source parity width exceeds replay format"
    let resolutions ← match j.getObjVal? "resolutions" with
      | .error _ => pure []
      | .ok encoded => do
        let raw ← fromJson? (α := List (List Nat)) encoded
        raw.mapM fun values => match values with
          | [pivot, pos, neg] => pure ⟨pivot, pos, neg⟩
          | _ => throw "invalid resolution support"
    return .given ⟨vars, ← j.getObjValAs? Bool "rhs"⟩
      (← j.getObjValAs? (List Nat) "support") resolutions
  else throw "unknown parity proof step"

def readImports (j : Json) : Except String (List Step × List (Nat × Clause)) := do
  let steps ← (← j.getObjValAs? (List Json) "steps").mapM readStep
  let entries ← (← j.getObjValAs? (List Json) "clauses").mapM fun e => do
    let i ← e.getObjValAs? Nat "row"
    let xs ← e.getObjValAs? (List Int) "lits"
    if xs.length > 6 || xs.contains 0 then throw "invalid emitted clause"
    return (i, xs.map literal)
  return (steps, entries)

def parseModel (n : Nat) (s : String) : Except String (Array Bool) := do
  let vals ← (tokens s).mapM fun x => required x.toInt? "invalid model literal"
  if vals.length != n then throw "model length mismatch"
  let mut out := #[]
  for (v, i) in vals.zipIdx do
    if v.natAbs != i + 1 then throw "invalid model variable order"
    out := out.push (decide (v > 0))
  return out

def replay (mode input artifact : String) (extra : List String) : IO Unit := do
  let (n, f) ← IO.ofExcept (parseCNF (← IO.FS.readFile input))
  if mode == "sat" then
    let as ← IO.ofExcept (parseModel n (← IO.FS.readFile artifact))
    unless CNF.eval (fun i => as[i]?.getD false) f.toList do
      throw (IO.userError "assignment falsifies the original formula")
  else
    let (steps, entries) ← if artifact == "-" then pure ([], []) else
      IO.ofExcept (Json.parse (← IO.FS.readFile artifact) >>= readImports)
    let some imported := checkedClauses f steps entries
      | throw (IO.userError "invalid premise or derived clause")
    if mode == "parity" then
      unless imported == [[]] do throw (IO.userError "missing parity contradiction")
    else if mode == "unsat" then
      let [lrat] := extra | throw (IO.userError "expected a proof path")
      let cert ← IO.ofExcept (LRAT.parseLRATProof (← IO.FS.readBinFile lrat))
      unless LRAT.check cert (f.toList ++ imported) do
        throw (IO.userError "LRAT did not refute the verified extension")
    else unless mode == "lemmas" do
      throw (IO.userError "unknown replay mode")
  IO.println s!"verified {mode}"
end Replay

def main : List String → IO Unit
  | ["axioms"] => pure ()
  | mode :: input :: artifact :: extra => Replay.replay mode input artifact extra
  | _ => throw (IO.userError "usage: replay <sat|unsat|parity|lemmas> <original.cnf> <model|imports|-> [LRAT]")
