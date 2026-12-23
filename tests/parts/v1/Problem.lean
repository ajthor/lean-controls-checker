/-! Two questions that share a definition: a small problem for the tests. -/

namespace CTRL0009

/-- `n` is twice some number. -/
def IsDouble (n : Nat) : Prop := ∃ k, n = 2 * k

/-- Every sum `n + n` is a double. True. -/
def Sums : Prop := ∀ n, IsDouble (n + n)

/-- Every number is a double. False. -/
def Everything : Prop := ∀ n, IsDouble n

end CTRL0009
