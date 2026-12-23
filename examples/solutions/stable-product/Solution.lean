import Problem
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.FinCases

open Matrix Filter Topology

open CTRL0001

/-- A matrix whose square is zero is stable. -/
lemma stable_of_sq {A : Matrix (Fin 2) (Fin 2) ℝ} (h : A ^ 2 = 0) : IsStable A := by
  intro x
  refine tendsto_const_nhds.congr' ?_
  filter_upwards [eventually_ge_atTop 2] with k hk
  rw [pow_eq_zero_of_le hk h, zero_mulVec]

/-- Two matrices that square to zero can have a product that grows by 4 at every step. -/
theorem solution : ¬ CTRL0001.Problem := by
  intro h
  have hA : IsStable !![0, 2; 0, 0] := stable_of_sq (by ext i j; fin_cases i <;> fin_cases j <;> simp [pow_two, Matrix.mul_apply])
  have hB : IsStable !![0, 0; 2, 0] := stable_of_sq (by ext i j; fin_cases i <;> fin_cases j <;> simp [pow_two, Matrix.mul_apply])
  have h1 := h _ _ hA hB ![1, 0]
  have hfix : ∀ k : ℕ, (1 : ℝ) ≤ (((!![0, 2; 0, 0] * !![0, 0; 2, 0] : Matrix (Fin 2) (Fin 2) ℝ) ^ k) *ᵥ ![1, 0]) 0 := by
    intro k
    have : ((!![0, 2; 0, 0] * !![0, 0; 2, 0] : Matrix (Fin 2) (Fin 2) ℝ) ^ k) *ᵥ ![1, 0] = ![4 ^ k, 0] := by
      induction k with
      | zero => simp
      | succ k ih =>
        rw [pow_succ', ← mulVec_mulVec, ih]
        ext i; fin_cases i <;> simp [mulVec, dotProduct, Fin.sum_univ_two, pow_succ'] ; ring
    rw [this]; simpa using one_le_pow₀ (by norm_num : (1 : ℝ) ≤ 4)
  have h2 := (continuous_apply (0 : Fin 2)).continuousAt.tendsto.comp h1
  have := ge_of_tendsto' h2 hfix
  norm_num at this
