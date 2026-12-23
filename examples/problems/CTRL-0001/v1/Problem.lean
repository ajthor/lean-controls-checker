import Mathlib.Topology.Instances.Matrix
import Mathlib.Topology.Instances.Real.Lemmas

open Matrix Filter Topology

namespace CTRL0001

/-- Every trajectory of `x(k+1) = A x(k)` tends to zero. -/
def IsStable (A : Matrix (Fin 2) (Fin 2) ℝ) : Prop :=
  ∀ x, Tendsto (fun k : ℕ => (A ^ k) *ᵥ x) atTop (𝓝 0)

/-- Is the product of two stable matrices always stable? -/
def Problem : Prop :=
  ∀ A B, IsStable A → IsStable B → IsStable (A * B)

end CTRL0001
