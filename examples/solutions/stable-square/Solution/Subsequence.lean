import Problem

open Matrix Filter Topology

/-- Every second state of a stable system still tends to zero. -/
theorem tendsto_even {n : ℕ} {A : Matrix (Fin n) (Fin n) ℝ} (h : CTRL0002.IsStable A)
    (x : Fin n → ℝ) : Tendsto (fun k : ℕ => (A ^ (2 * k)) *ᵥ x) atTop (𝓝 0) :=
  (h x).comp (tendsto_atTop_mono (fun k => Nat.le_mul_of_pos_left k two_pos) tendsto_id)
