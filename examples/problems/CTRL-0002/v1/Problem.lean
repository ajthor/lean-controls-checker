import Mathlib.Topology.Instances.Matrix
import Mathlib.Topology.Instances.Real.Lemmas

open Matrix Filter Topology

namespace CTRL0002

/-- Every trajectory of `x(k+1) = A x(k)` tends to zero. -/
def IsStable {n : ℕ} (A : Matrix (Fin n) (Fin n) ℝ) : Prop :=
  ∀ x, Tendsto (fun k : ℕ => (A ^ k) *ᵥ x) atTop (𝓝 0)

/-- Is the square of a stable matrix always stable? -/
def Problem : Prop :=
  ∀ (n : ℕ) (A : Matrix (Fin n) (Fin n) ℝ), IsStable A → IsStable (A ^ 2)

end CTRL0002
